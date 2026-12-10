import 'dart:io';
import 'package:material_ui/material_ui.dart';
import '../../auth/presentation/logout_service.dart';
import '../../../core/network/api_exception.dart';
import '../../../core/theme/app_colors.dart';
import '../../../core/theme/app_text_styles.dart';
import '../../../core/widgets/error_modal.dart';
import '../../recognition/data/recognition_api.dart';
import '../../recognition/presentation/recognition_form_screen.dart';
import '../../recognition/presentation/widgets/exit_confirmation_dialog.dart';
import 'camera_screen.dart';

class PhotoPreviewScreen extends StatefulWidget {
  final String imagePath;
  const PhotoPreviewScreen({super.key, required this.imagePath});

  @override
  State<PhotoPreviewScreen> createState() => _PhotoPreviewScreenState();
}

class _PhotoPreviewScreenState extends State<PhotoPreviewScreen> {
  final _api = RecognitionApi();
  bool _isRecognizing = false;

  Future<void> _recognize() async {
    setState(() => _isRecognizing = true);
    try {
      final result = await _api.recognize(File(widget.imagePath));
      if (!mounted) return;
      setState(() => _isRecognizing = false);
      Navigator.pushReplacement(
        context,
        MaterialPageRoute(
          builder: (_) => RecognitionFormScreen(
            imagePath: widget.imagePath,
            result: result,
          ),
        ),
      );
    } on ApiException catch (e) {
      if (!mounted) return;
      setState(() => _isRecognizing = false);
      _handleRecognitionError(e);
    } catch (e) {
      if (!mounted) return;
      setState(() => _isRecognizing = false);
      _showRetryableError(
        title: 'Ошибка распознавания',
        message: 'Не удалось выполнить распознавание: $e',
      );
    }
  }

  void _handleRecognitionError(ApiException e) {
    switch (e.code) {
      case ApiException.noFieldsDetected:
        ErrorModal.show(
          context,
          title: 'Маркировка не найдена',
          message: 'На фотографии не обнаружено ни одной маркировки. '
              'Наведите камеру на одну маркировку и сделайте новую фотографию.',
          onRetry: () {
            Navigator.pop(context);
            Navigator.pushReplacement(
              context,
              MaterialPageRoute(builder: (_) => const CameraScreen()),
            );
          },
          backButtonText: 'К съёмке',
        );
        break;
      case ApiException.imageTooLarge:
        _showRetryableError(
          title: 'Файл слишком большой',
          message: 'Фотография превышает допустимый размер.',
        );
        break;
      case ApiException.unsupportedImage:
        _showRetryableError(
          title: 'Неподдерживаемый формат',
          message: 'Фотография не может быть обработана. Переснимите.',
        );
        break;
      case ApiException.ocrUnavailable:
        _showRetryableError(
          title: 'Сервис распознавания недоступен',
          message: 'Модуль распознавания временно недоступен. Повторите позже.',
        );
        break;
      case ApiException.recognitionTimeout:
        _showRetryableError(
          title: 'Превышено время ожидания',
          message: 'Сервер не успел обработать фотографию. Повторите попытку.',
        );
        break;
      case ApiException.networkNotAllowed:
        ErrorModal.show(
          context,
          title: 'Сеть не разрешена',
          message: 'Подключение из неразрешённой сети. '
              'Используйте сеть предприятия.',
          onBack: () => Navigator.pop(context),
        );
        break;
      case ApiException.networkError:
      case ApiException.networkTimeout:
        _showRetryableError(
          title: 'Нет связи с сервером',
          message: 'Проверьте подключение к локальной сети и повторите.',
        );
        break;
      default:
        _showRetryableError(title: 'Ошибка распознавания', message: e.message);
    }
  }

  void _showRetryableError({required String title, required String message}) {
    ErrorModal.show(
      context,
      title: title,
      message: message,
      onRetry: () {
        Navigator.pop(context);
        _recognize();
      },
      backButtonText: 'К фото',
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Text('Предпросмотр'),
        actions: [
          TextButton(
            onPressed: () => ExitConfirmationDialog.show(
              context,
              onConfirm: () => LogoutService.perform(context),
            ),
            child: Text(
              'Выход',
              style: AppTextStyles.body.copyWith(
                decoration: TextDecoration.underline,
              ),
            ),
          ),
        ],
      ),
      body: Column(
        children: [
          Expanded(
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Container(
                decoration: BoxDecoration(
                  border: Border.all(color: AppColors.borderCard),
                  borderRadius: BorderRadius.circular(7),
                ),
                child: ClipRRect(
                  borderRadius: BorderRadius.circular(7),
                  child: Image.file(
                    File(widget.imagePath),
                    fit: BoxFit.contain,
                  ),
                ),
              ),
            ),
          ),
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 16),
            child: Text(
              'Проверьте читаемость и полноту кадра. '
              'В кадре должна быть одна маркировка.',
              style: AppTextStyles.caption,
            ),
          ),
          SafeArea(
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Row(
                children: [
                  Expanded(
                    child: SizedBox(
                      height: 48,
                      child: OutlinedButton(
                        onPressed: _isRecognizing
                            ? null
                            : () => Navigator.pushReplacement(
                                  context,
                                  MaterialPageRoute(
                                      builder: (_) => const CameraScreen()),
                                ),
                        child: const Text('Переснять'),
                      ),
                    ),
                  ),
                  const SizedBox(width: 16),
                  Expanded(
                    child: SizedBox(
                      height: 48,
                      child: ElevatedButton(
                        onPressed: _isRecognizing ? null : _recognize,
                        child: _isRecognizing
                            ? const SizedBox(
                                height: 20,
                                width: 20,
                                child: CircularProgressIndicator(
                                  strokeWidth: 2,
                                  color: AppColors.textOnPrimary,
                                ),
                              )
                            : const Text('Распознать'),
                      ),
                    ),
                  ),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }
}