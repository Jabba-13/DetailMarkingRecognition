import '../../../core/network/api_client.dart';
import '../domain/auth_tokens.dart';

class AuthApi {
  AuthApi({ApiClient? client}) : _api = client ?? ApiClient();
  final ApiClient _api;

  Future<AuthTokens> login(String username, String password) async {
    final deviceId = await _api.getDeviceId();
    final response = await _api.post<Map<String, dynamic>>(
      '/auth/login',
      data: {'username': username, 'password': password, 'device_id': deviceId},
      authenticated: false,
    );
    final tokens = AuthTokens.fromJson(response.data!);
    await _api.saveTokens(tokens);
    return tokens;
  }

  Future<bool> restoreSession() => _api.restoreSession();
  Future<void> logout() => _api.logout();
}
