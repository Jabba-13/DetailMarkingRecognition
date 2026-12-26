import 'package:flutter/material.dart';

import '../../../core/network/api_exception.dart';
import '../data/auth_api.dart';
import 'login_screen.dart';

class LogoutService {
  static Future<void> perform(BuildContext context, {AuthApi? authApi}) async {
    showDialog<void>(
      context: context,
      barrierDismissible: false,
      builder: (_) => const PopScope(
        canPop: false,
        child: Center(child: CircularProgressIndicator()),
      ),
    );
    String? message;
    try {
      await (authApi ?? AuthApi()).logout();
    } on ApiException {
      message =
          'Вы вышли на этом устройстве. Сервер не подтвердил отзыв сессии.';
    } finally {
      if (context.mounted) {
        Navigator.of(context).pushAndRemoveUntil(
          MaterialPageRoute(builder: (_) => LoginScreen(authApi: authApi)),
          (_) => false,
        );
        if (message != null) {
          ScaffoldMessenger.of(
            context,
          ).showSnackBar(SnackBar(content: Text(message)));
        }
      }
    }
  }
}
