import '../../../core/network/api_client.dart';
import '../domain/auth_tokens.dart';

class AuthApi {
  AuthApi({ApiClient? client}) : client = client ?? ApiClient();
  final ApiClient client;

  Future<AuthTokens> login(String username, String password) async {
    final deviceId = await client.getDeviceId();
    final response = await client.post<Map<String, dynamic>>(
      '/auth/login',
      data: {'username': username, 'password': password, 'device_id': deviceId},
      authenticated: false,
    );
    final tokens = AuthTokens.fromJson(response.data!);
    await client.saveTokens(tokens);
    return tokens;
  }

  Future<bool> restoreSession() => client.restoreSession();
  Future<void> logout() => client.logout();
}
