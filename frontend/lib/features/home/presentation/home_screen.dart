import 'package:flutter/material.dart';

import '../../auth/data/auth_api.dart';
import '../../auth/presentation/logout_service.dart';
import '../../camera/presentation/camera_screen.dart';
import '../../recognition/data/recognition_api.dart';
import '../../recognition/presentation/widgets/exit_confirmation_dialog.dart';
import 'history_dialog.dart';

class HomeScreen extends StatelessWidget {
  const HomeScreen({super.key, required this.authApi});

  final AuthApi authApi;

  void _showLogout(BuildContext context) {
    ScaffoldMessenger.of(context).removeCurrentSnackBar();
    ExitConfirmationDialog.show(
      context,
      onConfirm: () => LogoutService.perform(context, authApi: authApi),
    );
  }

  void _openCamera(BuildContext context) {
    if (ModalRoute.of(context)?.isCurrent != true) return;
    ScaffoldMessenger.of(context).removeCurrentSnackBar();
    Navigator.of(
      context,
    ).push(MaterialPageRoute<void>(builder: (_) => const CameraScreen()));
  }

  void _showHistory(BuildContext context) {
    if (ModalRoute.of(context)?.isCurrent != true) return;
    ScaffoldMessenger.of(context).removeCurrentSnackBar();
    showDialog<void>(
      context: context,
      builder: (_) =>
          HistoryDialog(api: RecognitionApi(client: authApi.client)),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        titleSpacing: 16,
        title: Row(
          children: [
            const Text('Главная'),
            const SizedBox(width: 12),
            Expanded(
              child: Tooltip(
                message: authApi.loginName,
                child: Text(
                  authApi.loginName,
                  textAlign: TextAlign.end,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: Theme.of(context).textTheme.bodyMedium,
                ),
              ),
            ),
          ],
        ),
        actions: [
          TextButton(
            onPressed: () => _showLogout(context),
            child: const Text('Выйти'),
          ),
          const SizedBox(width: 4),
        ],
      ),
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(28),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 420),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  ElevatedButton.icon(
                    onPressed: () => _openCamera(context),
                    icon: const Icon(Icons.document_scanner_outlined),
                    label: const Text('Распознать'),
                    style: ElevatedButton.styleFrom(
                      minimumSize: const Size(0, 72),
                    ),
                  ),
                  const SizedBox(height: 18),
                  OutlinedButton.icon(
                    onPressed: () => _showHistory(context),
                    icon: const Icon(Icons.history),
                    label: const Text('История'),
                    style: OutlinedButton.styleFrom(
                      minimumSize: const Size(0, 72),
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}
