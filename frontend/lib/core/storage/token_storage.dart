import 'dart:convert';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';

import '../../features/auth/domain/auth_tokens.dart';

class TokenStorage {
  TokenStorage({FlutterSecureStorage? storage})
    : _storage = storage ?? const FlutterSecureStorage();

  static const _tokensKey = 'auth_tokens';
  final FlutterSecureStorage _storage;

  // Пара токенов записывается целиком. Выход ждёт уже начатой записи.
  static Future<void> _pendingWrite = Future<void>.value();

  Future<void> _write(Future<void> Function() action) {
    final next = _pendingWrite.then((_) => action());
    _pendingWrite = next.catchError((Object _) {});
    return next;
  }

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
