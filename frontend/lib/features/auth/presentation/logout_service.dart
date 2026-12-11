import 'package:material_ui/material_ui.dart';

import '../../../core/network/api_exception.dart';
import '../data/auth_api.dart';
import 'login_screen.dart';

class LogoutService {
  static Future<void> perform(BuildContext context) async {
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
      await AuthApi().logout();
    } on ApiException {
      message =
          'Вы вышли на этом устройстве. Сервер не подтвердил отзыв сессии.';
    } finally {
      if (context.mounted) {
        Navigator.of(context).pushAndRemoveUntil(
          MaterialPageRoute(builder: (_) => const LoginScreen()),
          (_) => false,
        );
        if (message != null) {
          ScaffoldMessenger.of(context)
              .showSnackBar(SnackBar(content: Text(message)));
        }
      }
    }
  }
}
