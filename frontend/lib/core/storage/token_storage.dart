import 'dart:convert';
import 'dart:math';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';

import '../../features/auth/domain/auth_tokens.dart';

class TokenStorage {
  TokenStorage({FlutterSecureStorage? storage})
    : _storage = storage ?? const FlutterSecureStorage();

  static const _tokensKey = 'auth_tokens';
  static const _serverKey = 'api_base_url';
  static const _deviceIdKey = 'device_id';
  final FlutterSecureStorage _storage;

  // Пара токенов записывается целиком. Выход ждёт уже начатой записи.
  static Future<void> _pendingWrite = Future<void>.value();

  Future<T> _write<T>(Future<T> Function() action) {
    final next = _pendingWrite.then((_) => action());
    _pendingWrite = next.then<void>((_) {}, onError: (Object _) {});
    return next;
  }

  // Идентификатор установки сохраняется после выхода из аккаунта.
  Future<String> getDeviceId() => _write(() async {
    final stored = await _storage.read(key: _deviceIdKey);
    if (stored != null && RegExp(r'^[0-9a-f]{64}$').hasMatch(stored)) {
      return stored;
    }
    final random = Random.secure();
    final id = List.generate(
      32,
      (_) => random.nextInt(256).toRadixString(16).padLeft(2, '0'),
    ).join();
    await _storage.write(key: _deviceIdKey, value: id);
    return id;
  });

  Future<String?> readServer() async {
    await _pendingWrite;
    return _storage.read(key: _serverKey);
  }

  Future<void> saveServer(String url) =>
      _write(() => _storage.write(key: _serverKey, value: url));

  Future<void> saveTokens(String access, String refresh) => _write(
    () => _storage.write(
      key: _tokensKey,
      value: jsonEncode(
        AuthTokens(accessToken: access, refreshToken: refresh).toJson(),
      ),
    ),
  );

  Future<AuthTokens?> readTokens() async {
    await _pendingWrite;
    final value = await _storage.read(key: _tokensKey);
    if (value != null) {
      try {
        return AuthTokens.fromJson(jsonDecode(value) as Map<String, dynamic>);
      } on FormatException {
        await clearAll();
        return null;
      } on TypeError {
        await clearAll();
        return null;
      }
    }

    // Читаем токены предыдущей версии приложения.
    final access = await _storage.read(key: 'access_token');
    final refresh = await _storage.read(key: 'refresh_token');
    if (access == null ||
        refresh == null ||
        access.startsWith('mock_') ||
        refresh.startsWith('mock_')) {
      return null;
    }
    return AuthTokens(accessToken: access, refreshToken: refresh);
  }

  Future<String?> getAccessToken() async => (await readTokens())?.accessToken;
  Future<String?> getRefreshToken() async => (await readTokens())?.refreshToken;

  Future<void> clearAll() => _write(() async {
    for (final key in [
      _tokensKey,
      'access_token',
      'refresh_token',
      'failed_attempts',
      'blocked_until',
    ]) {
      await _storage.delete(key: key);
    }
  });
}
