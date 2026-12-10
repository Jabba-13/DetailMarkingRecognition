import 'package:material_ui/material_ui.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter_svg/flutter_svg.dart';
import '../../../core/network/api_exception.dart';
import '../../../core/storage/token_storage.dart';
import '../../../core/theme/app_colors.dart';
import '../../../core/theme/app_text_styles.dart';
import '../../../core/widgets/error_modal.dart';
import '../data/auth_api.dart';
import '../../camera/presentation/camera_screen.dart';

class LoginScreen extends StatefulWidget {
  const LoginScreen({super.key});
  @override
  State<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends State<LoginScreen> {
  final _loginController = TextEditingController();
  final _passwordController = TextEditingController();
  final _authApi = AuthApi();
  final _tokenStorage = TokenStorage();

  bool _obscurePassword = true;
  bool _isLoading = false;
  String? _blockedMessage;

  static const _maxAttempts = 3;
  static const _blockDuration = Duration(minutes: 10);

  @override
  void initState() {
    super.initState();
    _checkBlock();
  }

  Future<void> _checkBlock() async {
    final until = await _tokenStorage.getBlockedUntil();
    if (until == null) return;
    if (DateTime.now().isBefore(until)) {
      if (mounted) {
        setState(() {
          _blockedMessage = 'Слишком много неудачных попыток. '
              'Повторите через ${_fmt(until.difference(DateTime.now()))}.';
        });
      }
    } else {
      await _tokenStorage.resetAttempts();
    }
  }

  String _fmt(Duration d) {
    final m = d.inMinutes + (d.inSeconds % 60 > 0 ? 1 : 0);
    return '$m мин';
  }

  Future<void> _handleLogin() async {
    FocusScope.of(context).unfocus();
    if (_blockedMessage != null) return;

    if (_loginController.text.isEmpty || _passwordController.text.isEmpty) {
      ErrorModal.show(
        context,
        title: 'Ошибка ввода',
        message: 'Заполните логин и пароль.',
        onBack: () => Navigator.pop(context),
      );
      return;
    }

    setState(() => _isLoading = true);
    try {
      final tokens = await _authApi.login(
        _loginController.text.trim(),
        _passwordController.text,
      );
      await _tokenStorage.saveTokens(tokens.accessToken, tokens.refreshToken);
      await _tokenStorage.resetAttempts();
      if (mounted) _goToCamera();
    } on ApiException catch (e) {
      await _handleApiError(e);
    } catch (e) {
      if (mounted) {
        ErrorModal.show(context,
            title: 'Ошибка',
            message: 'Не удалось выполнить вход: $e',
            onBack: () => Navigator.pop(context));
      }
    } finally {
      if (mounted) setState(() => _isLoading = false);
    }
  }

  Future<void> _handleApiError(ApiException e) async {
    switch (e.code) {
      case ApiException.invalidCredentials:
        final attempts = (await _tokenStorage.getFailedAttempts()) + 1;
        if (attempts >= _maxAttempts) {
          await _tokenStorage.setBlockedUntil(DateTime.now().add(_blockDuration));
          await _tokenStorage.setFailedAttempts(0);
          if (mounted) {
            setState(() {
              _blockedMessage = 'Превышено число попыток. '
                  'Повторите через ${_fmt(_blockDuration)}.';
            });
          }
        } else {
          await _tokenStorage.setFailedAttempts(attempts);
          if (mounted) {
            ErrorModal.show(context,
                title: 'Неверные данные',
                message: 'Неверный логин или пароль. '
                    'Осталось попыток: ${_maxAttempts - attempts}.',
                onBack: () => Navigator.pop(context));
          }
        }
        break;
      case ApiException.adUnavailable:
        if (mounted) {
          ErrorModal.show(context,
              title: 'AD недоступен',
              message: 'Служба каталогов временно недоступна. Повторите позже.',
              onBack: () => Navigator.pop(context));
        }
        break;
      case ApiException.networkNotAllowed:
        if (mounted) {
          ErrorModal.show(context,
              title: 'Сеть не разрешена',
              message: 'Подключение из неразрешённой сети. '
                  'Используйте сеть предприятия.',
              onBack: () => Navigator.pop(context));
        }
        break;
      default:
        if (mounted) {
          ErrorModal.show(context,
              title: 'Ошибка входа',
              message: e.message,
              onBack: () => Navigator.pop(context));
        }
    }
  }

  void _goToCamera() {
    Navigator.pushReplacement(
      context,
      MaterialPageRoute(builder: (_) => const CameraScreen()),
    );
  }

  Future<void> _mockLogin() async {
    setState(() => _isLoading = true);
    await _tokenStorage.saveTokens(
      '${TokenStorage.mockPrefix}access',
      '${TokenStorage.mockPrefix}refresh',
    );
    if (mounted) {
      setState(() => _isLoading = false);
      _goToCamera();
    }
  }

  @override
  void dispose() {
    _loginController.dispose();
    _passwordController.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final blocked = _blockedMessage != null;
    return Scaffold(
      body: SafeArea(
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(24),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              const SizedBox(height: 20),
              Center(
                child: SvgPicture.asset(
                  'assets/images/brand-logo.svg',
                  height: 80,
                ),
              ),
              const SizedBox(height: 40),
              Container(
                padding: const EdgeInsets.all(16),
                decoration: BoxDecoration(
                  color: AppColors.surface,
                  border: Border.all(color: AppColors.borderCard),
                  borderRadius: BorderRadius.circular(7),
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text('Вход', style: AppTextStyles.h2),
                    const SizedBox(height: 20),
                    if (_blockedMessage != null)
                      Container(
                        padding: const EdgeInsets.all(12),
                        margin: const EdgeInsets.only(bottom: 16),
                        decoration: BoxDecoration(
                          color: AppColors.errorBg,
                          border: Border.all(
                            color: AppColors.error.withValues(alpha: 0.3),
                          ),
                          borderRadius: BorderRadius.circular(5),
                        ),
                        child: Text(
                          _blockedMessage!,
                          style: AppTextStyles.body
                              .copyWith(color: AppColors.error),
                        ),
                      ),
                    Text('Логин AD', style: AppTextStyles.caption),
                    TextField(
                      controller: _loginController,
                      enabled: !blocked && !_isLoading,
                      decoration: const InputDecoration(
                        hintText: 'Введите логин',
                      ),
                    ),
                    const SizedBox(height: 16),
                    Text('Пароль', style: AppTextStyles.caption),
                    TextField(
                      controller: _passwordController,
                      obscureText: _obscurePassword,
                      enabled: !blocked && !_isLoading,
                      decoration: const InputDecoration(
                        hintText: 'Введите пароль',
                      ),
                    ),
                    const SizedBox(height: 12),
                    Row(
                      children: [
                        SizedBox(
                          height: 24,
                          width: 24,
                          child: Checkbox(
                            value: !_obscurePassword,
                            onChanged: (v) =>
                                setState(() => _obscurePassword = !(v ?? false)),
                          ),
                        ),
                        const SizedBox(width: 8),
                        Text('Показать пароль',
                            style: AppTextStyles.body.copyWith(fontSize: 14)),
                      ],
                    ),
                    const SizedBox(height: 20),
                    SizedBox(
                      width: double.infinity,
                      child: ElevatedButton(
                        onPressed:
                            (_isLoading || blocked) ? null : _handleLogin,
                        child: _isLoading
                            ? const SizedBox(
                                height: 20,
                                width: 20,
                                child: CircularProgressIndicator(
                                  strokeWidth: 2,
                                  color: AppColors.textOnPrimary,
                                ),
                              )
                            : Text('Войти',
                                style: AppTextStyles.button.copyWith(fontSize: 16)),
                      ),
                    ),
                    if (kDebugMode) ...[
                      const SizedBox(height: 12),
                      SizedBox(
                        width: double.infinity,
                        child: OutlinedButton(
                          onPressed:
                              (_isLoading || blocked) ? null : _mockLogin,
                          child: Text(
                            'Войти в тестовом режиме (mock)',
                            style: AppTextStyles.button.copyWith(
                              color: AppColors.textPrimary,
                            ),
                          ),
                        ),
                      ),
                    ],
                  ],
                ),
              ),
              const SizedBox(height: 16),
              Text('Учётная запись предприятия',
                  style: AppTextStyles.caption),
            ],
          ),
        ),
      ),
    );
  }
}