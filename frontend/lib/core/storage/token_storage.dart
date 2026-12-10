import 'package:flutter_secure_storage/flutter_secure_storage.dart';

class TokenStorage {
  static const mockPrefix = 'mock_';
  static const _kAccess = 'access_token';
  static const _kRefresh = 'refresh_token';
  static const _kAttempts = 'failed_attempts';
  static const _kBlockedUntil = 'blocked_until';

  final _storage = const FlutterSecureStorage();

  Future<void> saveTokens(String access, String refresh) async {
    await _storage.write(key: _kAccess, value: access);
    await _storage.write(key: _kRefresh, value: refresh);
  }

  Future<String?> getAccessToken() => _storage.read(key: _kAccess);
  Future<String?> getRefreshToken() => _storage.read(key: _kRefresh);

  Future<bool> isMockMode() async {
    final t = await getAccessToken();
    return t != null && t.startsWith(mockPrefix);
  }

  Future<void> clearAll() async {
    await _storage.delete(key: _kAccess);
    await _storage.delete(key: _kRefresh);
  }

  // --- попытки входа ---
  Future<int> getFailedAttempts() async {
    final v = await _storage.read(key: _kAttempts);
    return int.tryParse(v ?? '0') ?? 0;
  }

  Future<void> setFailedAttempts(int n) async {
    await _storage.write(key: _kAttempts, value: n.toString());
  }

  Future<DateTime?> getBlockedUntil() async {
    final v = await _storage.read(key: _kBlockedUntil);
    return v == null ? null : DateTime.tryParse(v);
  }

  Future<void> setBlockedUntil(DateTime dt) async {
    await _storage.write(key: _kBlockedUntil, value: dt.toIso8601String());
  }

  Future<void> resetAttempts() async {
    await _storage.delete(key: _kAttempts);
    await _storage.delete(key: _kBlockedUntil);
  }
}