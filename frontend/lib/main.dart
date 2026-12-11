import 'package:material_ui/material_ui.dart';
import 'package:flutter/services.dart';
import 'app.dart';
import 'core/network/api_client.dart';
import 'features/auth/presentation/login_screen.dart';

// Глобальный ключ для управления навигацией из любого места
final GlobalKey<NavigatorState> navigatorKey = GlobalKey<NavigatorState>();

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();

  // Блокируем портретную ориентацию: приложение не должно
  await SystemChrome.setPreferredOrientations([
    DeviceOrientation.portraitUp,
  ]);

  // Когда обновить access-токен не удалось, тогда возвращаем пользователя на вход
  ApiClient().onAuthLost = () {
    navigatorKey.currentState?.pushAndRemoveUntil(
      MaterialPageRoute(builder: (_) => const LoginScreen()),
      (_) => false,
    );
  };

  runApp(const DetailMarkingApp());
}