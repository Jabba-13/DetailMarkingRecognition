import 'package:material_ui/material_ui.dart';
import '../../../core/storage/token_storage.dart';
import '../data/auth_api.dart';
import 'login_screen.dart';

/// Общий выход из системы: используется в CameraScreen,
/// PhotoPreviewScreen и RecognitionFormScreen.
class LogoutService {
  static Future<void> perform(BuildContext context) async {
    showDialog(
      context: context,
      barrierDismissible: false,
      builder: (_) => const Center(
        child: CircularProgressIndicator(color: Colors.white),
      ),
    );

    final storage = TokenStorage();
    final api = AuthApi();

    try {
      final rt = await storage.getRefreshToken();
      if (rt != null && !rt.startsWith(TokenStorage.mockPrefix)) {
        await api.logout(rt);
      }
    } catch (_) {
      // logout идемпотентен — сетевые ошибки игнорируем
    } finally {
      await storage.clearAll();
      if (context.mounted) {
        Navigator.pop(context);
        Navigator.pushAndRemoveUntil(
          context,
          MaterialPageRoute(builder: (_) => const LoginScreen()),
          (_) => false,
        );
      }
    }
  }
}