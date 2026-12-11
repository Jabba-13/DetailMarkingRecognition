// Подтверждение выхода из приложения.
import 'package:material_ui/material_ui.dart';

class ExitConfirmationDialog {
  static Future<void> show(
    BuildContext context, {
    required VoidCallback onConfirm,
  }) {
    return showDialog(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Выход из системы'),
        content: const Text('Вы уверены, что хотите завершить текущий сеанс?'),
        actions: [
          OutlinedButton(
            onPressed: () => Navigator.pop(ctx),
            style: OutlinedButton.styleFrom(
              side: const BorderSide(color: Colors.black12),
            ),
            child: const Text('Отмена', style: TextStyle(color: Colors.black)),
          ),
          ElevatedButton(
            onPressed: () {
              Navigator.pop(ctx);
              onConfirm();
            },
            style: ElevatedButton.styleFrom(
              backgroundColor: Colors.grey.shade300,
              foregroundColor: Colors.black,
              elevation: 0,
            ),
            child: const Text('Выйти'),
          ),
        ],
      ),
    );
  }
}
