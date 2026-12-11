import 'package:dio/dio.dart';
import '../../../core/network/api_client.dart';
import '../../../core/network/api_exception.dart';

class AuthTokens {
  final String accessToken;
  final String refreshToken;
  AuthTokens({required this.accessToken, required this.refreshToken});
}

class AuthApi {
  final _api = ApiClient();

  Future<AuthTokens> login(String username, String password) async {
    try {
      final resp = await _api.post('/auth/login', data: {
        'username': username,
        'password': password,
      });
      final d = resp.data as Map<String, dynamic>;
      return AuthTokens(
        accessToken: d['access_token'] as String,
        refreshToken: d['refresh_token'] as String,
      );
    } on DioException catch (e) {
      throw ApiException.fromDioException(e);
    }
  }

  Future<void> logout(String refreshToken) async {
    try {
      await _api.post('/auth/logout', data: {'refresh_token': refreshToken});
    } on DioException {
    }
  }
}