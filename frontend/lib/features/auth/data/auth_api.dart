import '../../../core/network/api_client.dart';
import '../domain/auth_tokens.dart';

class AuthApi {
  AuthApi({ApiClient? client}) : client = client ?? ApiClient();
  final ApiClient client;
  String? _loginName;
  String get loginName => _loginName ?? 'Пользователь';

  Future<AuthTokens> login(String username, String password) async {
    final deviceId = await client.getDeviceId();
    final response = await client.post<Map<String, dynamic>>(
      '/auth/login',
      data: {'username': username, 'password': password, 'device_id': deviceId},
      authenticated: false,
    );
    final tokens = AuthTokens.fromJson(response.data!);
    await client.saveTokens(tokens);
    final login = response.data?['ad_login'];
    _loginName = login is String && login.trim().isNotEmpty
        ? login.trim()
        : username.trim();
    return tokens;
  }

  Future<bool> restoreSession() async {
    _loginName = null;
    if (!await client.restoreSession()) return false;
    _loginName = await client.sessionLogin();
    return true;
  }

  Future<void> logout() async {
    _loginName = null;
    await client.logout();
  }
}
