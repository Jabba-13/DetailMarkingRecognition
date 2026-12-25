import 'package:flutter/material.dart';

import '../../camera/presentation/camera_screen.dart';

class HomeScreen extends StatelessWidget {
  const HomeScreen({super.key});

  void _openCamera(BuildContext context) {
    if (ModalRoute.of(context)?.isCurrent != true) return;
    ScaffoldMessenger.of(context).removeCurrentSnackBar();
    Navigator.of(
      context,
    ).push(MaterialPageRoute<void>(builder: (_) => const CameraScreen()));
  }

  void _showHistoryNotice(BuildContext context) {
    ScaffoldMessenger.of(context)
      ..removeCurrentSnackBar()
      ..showSnackBar(
        const SnackBar(content: Text('Просмотр истории пока недоступен.')),
      );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Главная')),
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
                    onPressed: () => _showHistoryNotice(context),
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
