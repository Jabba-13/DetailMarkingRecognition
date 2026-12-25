import 'package:flutter/material.dart';

import '../../../core/network/api_client.dart';
import '../../../core/theme/app_colors.dart';

class ServerDialog extends StatefulWidget {
  const ServerDialog({super.key, required this.client});

  final ApiClient client;

  @override
  State<ServerDialog> createState() => _ServerDialogState();
}

class _ServerDialogState extends State<ServerDialog> {
  late final _address = TextEditingController(
    text: widget.client.serverAddress,
  );
  String? _error;
  bool _checking = false;
  bool _saving = false;
  bool _reachable = false;

  bool get _busy => _checking || _saving;

  @override
  void dispose() {
    _address.dispose();
    super.dispose();
  }

  Future<void> _submit({required bool save}) async {
    if (_busy) return;
    final value = _address.text;
    try {
      ApiClient.serverUrl(value);
    } on FormatException catch (error) {
      setState(() => _error = error.message);
      return;
    }
    FocusScope.of(context).unfocus();
    setState(() {
      _error = null;
      _reachable = false;
      _saving = save;
      _checking = !save;
    });
    try {
      if (save) {
        final changed = await widget.client.changeServer(value);
        if (mounted) Navigator.pop(context, changed);
      } else {
        final ok = await widget.client.checkServer(value);
        if (!mounted) return;
        setState(() {
          _reachable = ok;
          if (!ok) _error = 'Сервер не подтвердил готовность.';
        });
      }
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _error = save
            ? 'Не удалось сохранить адрес.'
            : 'Нет связи с сервером. Проверьте адрес и сеть.';
      });
    } finally {
      if (mounted) {
        setState(() {
          _saving = false;
          _checking = false;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    return PopScope(
      canPop: !_saving,
      child: AlertDialog(
        scrollable: true,
        title: const Text('Настройки подключения'),
        content: SizedBox(
          width: 360,
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              TextField(
                controller: _address,
                enabled: !_busy,
                autocorrect: false,
                enableSuggestions: false,
                keyboardType: TextInputType.url,
                onChanged: (_) => setState(() {
                  _error = null;
                  _reachable = false;
                }),
                onSubmitted: (_) => _submit(save: false),
                decoration: InputDecoration(
                  labelText: 'Адрес сервера',
                  hintText: '192.168.1.105:28000',
                  helperText:
                      'Без схемы и порта используется HTTP и порт 28000.',
                  helperMaxLines: 3,
                  errorText: _error,
                  errorMaxLines: 3,
                ),
              ),
              const SizedBox(height: 12),
              OutlinedButton(
                onPressed: _busy ? null : () => _submit(save: false),
                child: Text(_checking ? 'Проверяем…' : 'Проверить'),
              ),
              if (_reachable)
                const Text(
                  'Сервер доступен',
                  textAlign: TextAlign.center,
                  style: TextStyle(color: AppColors.success),
                ),
            ],
          ),
        ),
        actions: [
          TextButton(
            onPressed: _saving ? null : () => Navigator.pop(context),
            child: const Text('Отмена'),
          ),
          ElevatedButton(
            onPressed: _busy ? null : () => _submit(save: true),
            child: const Text('Сохранить'),
          ),
        ],
      ),
    );
  }
}
