import 'dart:convert';

import 'package:dio/dio.dart';
import 'package:flutter/foundation.dart';

import '../../features/auth/domain/auth_tokens.dart';
import '../storage/token_storage.dart';
import 'api_exception.dart';

class ApiClient {
  ApiClient._internal({Dio? dio, TokenStorage? storage})
    : _dio =
          dio ??
          Dio(
            BaseOptions(
              baseUrl: apiBaseUrl(
                const String.fromEnvironment(
                  'API_BASE_URL',
                  defaultValue: 'http://10.0.2.2:28000/api',
                ),
              ),
              connectTimeout: const Duration(seconds: 10),
              receiveTimeout: const Duration(minutes: 2),
              sendTimeout: const Duration(seconds: 30),
            ),
          ),
      _storage = storage ?? TokenStorage();

  static const allowServerChange = bool.fromEnvironment(
    'ALLOW_SERVER_CHANGE',
    defaultValue: !kReleaseMode || !bool.hasEnvironment('API_BASE_URL'),
  );

  static final _instance = ApiClient._internal();

  factory ApiClient({Dio? dio, TokenStorage? storage}) =>
      dio == null && storage == null
      ? _instance
      : ApiClient._internal(dio: dio, storage: storage);

  final Dio _dio;
  final TokenStorage _storage;
  Future<void>? _refreshFuture;
  int _sessionVersion = 0;
  VoidCallback? onAuthLost;

  Future<String> getDeviceId() => _storage.getDeviceId();

  static String apiBaseUrl(String value) {
    final uri = Uri.parse(value);
    if (!['http', 'https'].contains(uri.scheme) ||
        uri.host.isEmpty ||
        uri.hasQuery ||
        uri.hasFragment ||
        uri.userInfo.isNotEmpty) {
      throw ArgumentError('API_BASE_URL должен быть HTTP(S)-адресом сервера');
    }
    final base = value.replaceFirst(RegExp(r'/+$'), '');
    return base.endsWith('/api') ? base : '$base/api';
  }

  String get serverAddress =>
      _dio.options.baseUrl.replaceFirst(RegExp(r'/api$'), '');

  static String serverUrl(String input) {
    final text = input.trim();
    const invalid = FormatException(
      'Введите IP или домен, например 192.168.1.105:28000',
    );
    if (text.isEmpty || RegExp(r'[\s\\@%?#]').hasMatch(text)) throw invalid;
    final bare = !text.contains('://');
    final url = bare ? 'http://$text' : text;
    final uri = Uri.tryParse(url);
    if (uri == null ||
        !['http', 'https'].contains(uri.scheme) ||
        uri.host.isEmpty ||
        RegExp(r':(?:/|$)').hasMatch(url.split('://').last) ||
        !['', '/', '/api', '/api/'].contains(uri.path) ||
        uri.port < 1 ||
        uri.port > 65535) {
      throw invalid;
    }
    final host = uri.host;
    if (RegExp(r'^[0-9.]+$').hasMatch(host)) {
      final parts = host.split('.');
      if (parts.length != 4 ||
          parts.any(
            (part) =>
                !RegExp(r'^(0|[1-9]\d{0,2})$').hasMatch(part) ||
                int.parse(part) > 255,
          )) {
        throw invalid;
      }
    } else if (!host.contains(':')) {
      final label = RegExp(r'^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$');
      if (host.length > 253 || !host.split('.').every(label.hasMatch)) {
        throw invalid;
      }
    }
    final base = bare && !RegExp(r':\d+(?:/|$)').hasMatch(text)
        ? uri.replace(port: 28000)
        : uri;
    return apiBaseUrl(base.origin);
  }

  Future<void> loadServer() async {
    final saved = await _storage.readServer();
    if (saved == _dio.options.baseUrl) return;
    if (saved != null && allowServerChange) {
      _dio.options.baseUrl = apiBaseUrl(saved);
    } else {
      // У старых сборок нет адреса, к которому относится сохранённый сеанс.
      await _storage.clearAll();
      await _storage.saveServer(_dio.options.baseUrl);
    }
  }

  Future<bool> checkServer(String input) async {
    final url = serverUrl(input);
    final response = await _dio
        .get<dynamic>(
          Uri.parse(url).resolve('/health').toString(),
          options: Options(
            followRedirects: false,
            receiveTimeout: const Duration(seconds: 5),
          ),
        )
        .timeout(const Duration(seconds: 6));
    final data = response.data;
    return response.statusCode == 200 && data is Map && data['status'] == 'ok';
  }

  Future<bool> changeServer(String input) async {
    if (!allowServerChange) throw StateError('Адрес задан при сборке');
    final url = serverUrl(input);
    if (url == _dio.options.baseUrl) return false;
    _sessionVersion++;
    _refreshFuture = null;
    await _storage.clearAll();
    await _storage.saveServer(url);
    _dio.options.baseUrl = url;
    return true;
  }

  Future<void> saveTokens(AuthTokens tokens) async {
    _sessionVersion++;
    _refreshFuture = null;
    await _storage.saveTokens(tokens.accessToken, tokens.refreshToken);
  }

  // Логин из access-токена используется только для подписи на экране.
  Future<String?> sessionLogin() async {
    final parts = (await _storage.readTokens())?.accessToken.split('.');
    if (parts == null || parts.length != 3) return null;
    try {
      final data = base64Url.decode(base64Url.normalize(parts[1]));
      final claims = jsonDecode(utf8.decode(data));
      final login = claims is Map ? claims['ad_login'] : null;
      if (login is String && login.trim().isNotEmpty) return login.trim();
    } on FormatException {
      return null;
    }
    return null;
  }

  Future<bool> restoreSession() async {
    if (await _storage.readTokens() == null) return false;
    await _refresh();
    return true;
  }

  Future<void> logout() async {
    // Ответ уже начатого refresh больше не может восстановить эту сессию.
    _sessionVersion++;
    _refreshFuture = null;
    final tokens = await _storage.readTokens();
    await _storage.clearAll();
    if (tokens == null) return;
    try {
      await _dio.post<void>(
        '/auth/logout',
        data: {'refresh_token': tokens.refreshToken},
      );
    } on DioException catch (error) {
      throw ApiException.fromDioException(error);
    }
  }

  Future<void> _loseSession(int version) async {
    if (version != _sessionVersion) return;
    _sessionVersion++;
    _refreshFuture = null;
    await _storage.clearAll();
    if (_sessionVersion == version + 1) onAuthLost?.call();
  }

  Future<void> _refresh({String? failedAccessToken}) async {
    final tokens = await _storage.readTokens();
    // Другой запрос уже обновил ту пару, с которой пришёл поздний 401.
    if (failedAccessToken != null &&
        tokens != null &&
        tokens.accessToken != failedAccessToken) {
      return;
    }
    final pending = _refreshFuture ??= _performRefresh();
    try {
      await pending;
    } finally {
      if (identical(_refreshFuture, pending)) _refreshFuture = null;
    }
  }

  Future<void> _performRefresh() async {
    final version = _sessionVersion;
    final tokens = await _storage.readTokens();
    if (version != _sessionVersion) return;
    if (tokens == null) {
      await _loseSession(version);
      throw ApiException(
        code: ApiException.invalidRefreshToken,
        message: 'Войдите в приложение снова',
        statusCode: 401,
      );
    }
    try {
      final response = await _dio.post<Map<String, dynamic>>(
        '/auth/refresh',
        data: {'refresh_token': tokens.refreshToken},
      );
      final next = AuthTokens.fromJson(response.data!);
      if (version != _sessionVersion) {
        throw ApiException(
          code: 'SESSION_CHANGED',
          message: 'Сессия завершена',
          statusCode: 401,
        );
      }
      await _storage.saveTokens(next.accessToken, next.refreshToken);
    } on DioException catch (error) {
      if (error.response?.statusCode == 401) {
        await _loseSession(version);
      }
      // Сетевой сбой или 503 сохраняет refresh для следующей попытки.
      throw ApiException.fromDioException(error);
    }
  }

  Future<Response<T>> _request<T>(
    String method,
    String path, {
    dynamic data,
    Future<FormData> Function()? form,
    Map<String, dynamic>? queryParameters,
    bool authenticated = true,
  }) async {
    final version = _sessionVersion;
    for (var attempt = 0; attempt < 2; attempt++) {
      final access = authenticated ? await _storage.getAccessToken() : null;
      try {
        final body = form == null ? data : await form();
        if (version != _sessionVersion) {
          throw ApiException(
            code: 'SESSION_CHANGED',
            message: 'Сессия завершена',
            statusCode: 401,
          );
        }
        return await _dio.request<T>(
          path,
          data: body,
          queryParameters: queryParameters,
          options: Options(
            method: method,
            headers: {if (access != null) 'Authorization': 'Bearer $access'},
          ),
        );
      } on DioException catch (error) {
        final exception = ApiException.fromDioException(error);
        final invalidAccess =
            exception.statusCode == 401 &&
            (exception.code == ApiException.accessTokenExpired ||
                exception.code == ApiException.invalidAccessToken);
        if (!authenticated || !invalidAccess) throw exception;
        if (version != _sessionVersion) throw exception;
        if (attempt == 1) {
          await _loseSession(version);
          throw exception;
        }
        await _refresh(failedAccessToken: access);
        if (version != _sessionVersion) throw exception;
      }
    }
    throw StateError('Исчерпаны попытки запроса');
  }

  Future<Response<T>> get<T>(
    String path, {
    Map<String, dynamic>? queryParameters,
  }) => _request<T>('GET', path, queryParameters: queryParameters);

  Future<Response<T>> post<T>(
    String path, {
    dynamic data,
    bool authenticated = true,
  }) => _request<T>('POST', path, data: data, authenticated: authenticated);

  Future<Response<T>> postMultipart<T>(
    String path,
    Future<FormData> Function() form,
  ) => _request<T>('POST', path, form: form);
}
