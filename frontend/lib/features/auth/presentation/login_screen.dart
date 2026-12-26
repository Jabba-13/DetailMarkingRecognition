import 'package:flutter/material.dart';
import 'package:flutter_svg/flutter_svg.dart';

import '../../../core/network/api_client.dart';
import '../../../core/network/api_exception.dart';
import '../../../core/theme/app_colors.dart';
import '../../../core/theme/app_text_styles.dart';
import '../../../core/widgets/error_modal.dart';
import '../data/auth_api.dart';
import '../../home/presentation/home_screen.dart';
import 'server_dialog.dart';

class LoginScreen extends StatefulWidget {
  const LoginScreen({super.key, this.authApi});

  final AuthApi? authApi;

  @override
  State<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends State<LoginScreen> {
  final _loginController = TextEditingController();
  final _passwordController = TextEditingController();
  late final _authApi = widget.authApi ?? AuthApi();
  bool _obscurePassword = true;
  bool _isLoading = false;
  bool _restoring = true;
  String? _restoreError;

  @override
  void initState() {
    super.initState();
    _restoreSession();
  }

  Future<void> _restoreSession() async {
    setState(() {
      _restoring = true;
      _restoreError = null;
    });
    try {
      await _authApi.client.loadServer();
      if (await _authApi.restoreSession() && mounted) _goHome();
    } on ApiException catch (error) {
      if (mounted && !error.isSessionError) {
        setState(() => _restoreError = error.message);
      }
    } catch (_) {
      if (mounted) {
        setState(() => _restoreError = 'Не удалось восстановить сессию');
      }
    } finally {
      if (mounted) setState(() => _restoring = false);
    }
  }

  Future<void> _editServer() async {
    if (_restoring || _isLoading) return;
    FocusScope.of(context).unfocus();
    final changed = await showDialog<bool>(
      context: context,
      barrierDismissible: false,
      builder: (_) => ServerDialog(client: _authApi.client),
    );
    if (!mounted || changed != true) return;
    _loginController.clear();
    _passwordController.clear();
    setState(() {
      _obscurePassword = true;
      _restoreError = null;
    });
  }

  Future<void> _handleLogin() async {
    if (_isLoading || _restoring) return;
    FocusScope.of(context).unfocus();
    if (_loginController.text.trim().isEmpty ||
        _passwordController.text.isEmpty) {
      ErrorModal.show(
        context,
        title: 'Проверка данных',
        message: 'Заполните логин и пароль.',
      );
      return;
    }
    setState(() => _isLoading = true);
    try {
      await _authApi.login(
        _loginController.text.trim(),
        _passwordController.text,
      );
      _passwordController.clear();
      if (mounted) _goHome();
    } on ApiException catch (error) {
      if (!mounted) return;
      final seconds = error.retryAfterSeconds;
      ErrorModal.show(
        context,
        title: error.code == ApiException.loginRateLimited
            ? 'Слишком много попыток'
            : 'Не удалось войти',
        message: seconds == null
            ? error.message
            : '${error.message}\nПовторите через $seconds сек.',
      );
    } catch (_) {
      if (mounted) {
        ErrorModal.show(
          context,
          title: 'Не удалось войти',
          message: 'Сервер вернул некорректный ответ.',
        );
      }
    } finally {
      if (mounted) setState(() => _isLoading = false);
    }
  }

  void _goHome() => Navigator.pushReplacement(
    context,
    MaterialPageRoute(builder: (_) => HomeScreen(authApi: _authApi)),
  );

  @override
  void dispose() {
    _loginController.dispose();
    _passwordController.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(
      title: const Text('Авторизация'),
      automaticallyImplyLeading: false,
    ),
    body: _restoring
        ? const Center(child: CircularProgressIndicator())
        : SingleChildScrollView(
            padding: const EdgeInsets.all(24),
            child: AutofillGroup(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  const SizedBox(height: 20),
                  GestureDetector(
                    behavior: HitTestBehavior.opaque,
                    onLongPress: ApiClient.allowServerChange && !_isLoading
                        ? _editServer
                        : null,
                    child: SvgPicture.asset(
                      'assets/images/brand-logo.svg',
                      height: 80,
                    ),
                  ),
                  if (ApiClient.allowServerChange) ...[
                    const SizedBox(height: 8),
                    TextButton.icon(
                      onPressed: _isLoading ? null : _editServer,
                      icon: const Icon(Icons.dns_outlined, size: 18),
                      label: Text(
                        _authApi.client.serverAddress,
                        textAlign: TextAlign.center,
                      ),
                    ),
                  ],
                  const SizedBox(height: 20),
                  Text('Вход', style: AppTextStyles.h2),
                  const SizedBox(height: 16),
                  if (_restoreError != null) ...[
                    Text(
                      _restoreError!,
                      style: const TextStyle(color: AppColors.error),
                    ),
                    TextButton(
                      onPressed: _restoreSession,
                      child: const Text('Повторить подключение'),
                    ),
                    const SizedBox(height: 12),
                  ],
                  TextField(
                    controller: _loginController,
                    enabled: !_isLoading,
                    autofillHints: const [AutofillHints.username],
                    autocorrect: false,
                    textInputAction: TextInputAction.next,
                    decoration: const InputDecoration(labelText: 'Логин AD'),
                  ),
                  const SizedBox(height: 16),
                  TextField(
                    controller: _passwordController,
                    enabled: !_isLoading,
                    obscureText: _obscurePassword,
                    autofillHints: const [AutofillHints.password],
                    autocorrect: false,
                    enableSuggestions: false,
                    textInputAction: TextInputAction.done,
                    onSubmitted: (_) => _handleLogin(),
                    decoration: InputDecoration(
                      labelText: 'Пароль',
                      suffixIcon: IconButton(
                        tooltip: _obscurePassword
                            ? 'Показать пароль'
                            : 'Скрыть пароль',
                        onPressed: () => setState(
                          () => _obscurePassword = !_obscurePassword,
                        ),
                        icon: Icon(
                          _obscurePassword
                              ? Icons.visibility
                              : Icons.visibility_off,
                        ),
                      ),
                    ),
                  ),
                  const SizedBox(height: 24),
                  ElevatedButton(
                    onPressed: _isLoading ? null : _handleLogin,
                    child: _isLoading
                        ? const SizedBox(
                            width: 20,
                            height: 20,
                            child: CircularProgressIndicator(strokeWidth: 2),
                          )
                        : const Text('Войти'),
                  ),
                  const SizedBox(height: 16),
                  Text(
                    'Учётная запись предприятия',
                    style: AppTextStyles.caption,
                  ),
                ],
              ),
            ),
          ),
  );
}
