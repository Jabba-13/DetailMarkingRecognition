import 'package:dio/dio.dart';
import 'package:flutter/foundation.dart';
import '../storage/token_storage.dart';
import 'api_exception.dart';

class ApiClient {
  ApiClient._internal() {
    _dio = Dio(BaseOptions(
      baseUrl: const String.fromEnvironment(
        'API_BASE_URL',
        defaultValue: 'http://10.0.2.2:8000',
      ),
      connectTimeout: const Duration(seconds: 10),
      receiveTimeout: const Duration(seconds: 30),
      sendTimeout: const Duration(seconds: 30),
    ));

    _dio.interceptors.add(InterceptorsWrapper(
      onRequest: (options, handler) async {
        final token = await _storage.getAccessToken();
        if (token != null) {
          options.headers['Authorization'] = 'Bearer $token';
        }
        handler.next(options);
      },
      onError: (error, handler) async {
        final is401 = error.response?.statusCode == 401;
        final alreadyRetried = error.requestOptions.extra['_retried'] == true;
        final isMultipart = error.requestOptions.data is FormData;
        final code = _extractErrorCode(error.response);

        final canRetry = is401 &&
            !alreadyRetried &&
            !isMultipart &&
            (code == ApiException.accessTokenExpired ||
                code == ApiException.invalidAccessToken);

        if (canRetry) {
          final ok = await tryRefresh();
          if (ok) {
            try {
              final token = await _storage.getAccessToken();
              error.requestOptions.extra['_retried'] = true;
              if (token != null) {
                error.requestOptions.headers['Authorization'] = 'Bearer $token';
              }
              final resp = await _dio.fetch(error.requestOptions);
              handler.resolve(resp);
              return;
            } catch (_) {
              // падаем в обычную обработку
            }
          } else {
            onAuthLost?.call();
          }
        }
        handler.next(error);
      },
    ));
  }

  static final ApiClient _instance = ApiClient._internal();
  factory ApiClient() => _instance;

  late final Dio _dio;
  final TokenStorage _storage = TokenStorage();

  /// Вызывается, когда обновить access-токен не удалось.
  /// Приложение должно вернуть пользователя на экран входа.
  VoidCallback? onAuthLost;

  /// Публичный метод — используется в RecognitionApi для повторной
  /// отправки multipart-запроса с новым FormData после refresh.
  Future<bool> tryRefresh() async {
    final refresh = await _storage.getRefreshToken();
    if (refresh == null) {
      await _storage.clearAll();
      return false;
    }
    try {
      final raw = Dio(BaseOptions(baseUrl: _dio.options.baseUrl));
      final resp = await raw.post('/auth/refresh', data: {'refresh_token': refresh});
      final d = resp.data as Map<String, dynamic>;
      await _storage.saveTokens(
        d['access_token'] as String,
        d['refresh_token'] as String,
      );
      return true;
    } catch (_) {
      await _storage.clearAll();
      return false;
    }
  }

  static String? _extractErrorCode(Response? response) {
    final data = response?.data;
    if (data is Map && data['error'] is Map) {
      return (data['error'] as Map)['code']?.toString();
    }
    return null;
  }

  Future<Response<T>> get<T>(String path, {Map<String, dynamic>? queryParameters}) =>
      _dio.get<T>(path, queryParameters: queryParameters);

  Future<Response<T>> post<T>(String path, {dynamic data}) =>
      _dio.post<T>(path, data: data);

  Future<Response<T>> postMultipart<T>(String path, FormData data) =>
      _dio.post<T>(path, data: data);
}