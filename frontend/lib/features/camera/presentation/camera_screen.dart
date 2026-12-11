import 'dart:async';
import 'dart:io';

import 'package:material_ui/material_ui.dart';
import 'package:flutter/services.dart';
import 'package:camera/camera.dart';

import '../../auth/presentation/logout_service.dart';
import '../../../core/theme/app_colors.dart';
import '../../../core/theme/app_text_styles.dart';
import 'photo_preview_screen.dart';
import '../../../features/recognition/presentation/widgets/exit_confirmation_dialog.dart';

class CameraScreen extends StatefulWidget {
  const CameraScreen({super.key});

  @override
  State<CameraScreen> createState() => _CameraScreenState();
}

class _CameraScreenState extends State<CameraScreen>
    with WidgetsBindingObserver {
  CameraController? _controller;
  bool _isCameraInitialized = false;
  bool _initializing = false;
  bool _takingPicture = false;
  bool _showingPhoto = false;
  bool _appActive = true;
  bool _changingZoom = false;
  int _generation = 0;
  String? _cameraError;

  double _currentZoomLevel = 1.0;
  double _baseZoomLevel = 1.0;
  double _minAvailableZoom = 1.0;
  double _maxAvailableZoom = 1.0;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _initCamera();
  }

  Future<void> _releaseCamera() async {
    _generation++;
    final controller = _controller;
    _controller = null;
    if (mounted) setState(() => _isCameraInitialized = false);
    try {
      await controller?.dispose();
    } on CameraException {
      // Контроллер мог уже закрыться при смене состояния приложения.
    }
  }

  Future<void> _initCamera() async {
    if (!mounted ||
        _initializing ||
        _showingPhoto ||
        !_appActive ||
        _controller?.value.isInitialized == true)
      return;
    _initializing = true;
    final generation = ++_generation;
    setState(() => _cameraError = null);
    CameraController? candidate;
    try {
      final cameras = await availableCameras();
      if (!mounted || generation != _generation) return;
      if (cameras.isEmpty)
        throw CameraException('NO_CAMERA', 'Камера не найдена');
      final back = cameras.firstWhere(
        (camera) => camera.lensDirection == CameraLensDirection.back,
        orElse: () => cameras.first,
      );
      candidate = CameraController(
        back,
        ResolutionPreset.veryHigh,
        enableAudio: false,
      );
      _controller = candidate;
      await candidate.initialize();
      await candidate.lockCaptureOrientation(DeviceOrientation.portraitUp);
      final minZoom = await candidate.getMinZoomLevel();
      final maxZoom = await candidate.getMaxZoomLevel();
      if (!mounted || generation != _generation) return;
      setState(() {
        _minAvailableZoom = minZoom;
        _maxAvailableZoom = maxZoom;
        _currentZoomLevel = minZoom;
        _isCameraInitialized = true;
      });
    } catch (error) {
      if (identical(_controller, candidate)) _controller = null;
      await candidate?.dispose();
      if (mounted && generation == _generation) {
        setState(() {
          _isCameraInitialized = false;
          _cameraError =
              error is CameraException &&
                  [
                    'CameraAccessDenied',
                    'CameraAccessDeniedWithoutPrompt',
                    'CameraAccessRestricted',
                  ].contains(error.code)
              ? 'Разрешите доступ к камере в настройках приложения.'
              : 'Не удалось запустить камеру. Повторите попытку.';
        });
      }
    } finally {
      _initializing = false;
      if (mounted &&
          _appActive &&
          !_showingPhoto &&
          generation != _generation &&
          _controller == null) {
        _initCamera();
      }
    }
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    _appActive = state == AppLifecycleState.resumed;
    if (_appActive) {
      _initCamera();
    } else {
      unawaited(_releaseCamera());
    }
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _generation++;
    final controller = _controller;
    _controller = null;
    if (controller != null) unawaited(controller.dispose());
    super.dispose();
  }

  Future<void> _takePicture() async {
    final controller = _controller;
    if (_takingPicture || controller == null || !controller.value.isInitialized)
      return;
    setState(() => _takingPicture = true);
    File? photo;
    try {
      final picture = await controller.takePicture();
      photo = File(picture.path);
      if (!mounted) return;
      _showingPhoto = true;
      await _releaseCamera();
      if (!mounted) return;
      final saved = await Navigator.push<bool>(
        context,
        MaterialPageRoute(
          builder: (_) => PhotoPreviewScreen(imagePath: picture.path),
        ),
      );
      if (mounted && saved == true) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(
            content: Text('Результат успешно сохранён!'),
            backgroundColor: AppColors.success,
          ),
        );
      }
    } on CameraException {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(
            content: Text('Не удалось сделать снимок. Повторите попытку.'),
            backgroundColor: AppColors.error,
          ),
        );
      }
    } finally {
      _showingPhoto = false;
      if (mounted) {
        setState(() => _takingPicture = false);
        _initCamera();
      }
      if (photo != null) {
        try {
          await photo.delete();
        } on FileSystemException {
          /* Уже удалено. */
        }
      }
    }
  }

  Future<void> _setZoom(double zoom) async {
    if (_changingZoom || _controller == null) return;
    _changingZoom = true;
    try {
      await _controller!.setZoomLevel(zoom);
      _currentZoomLevel = zoom;
    } on CameraException {
      // Камера могла освободиться при сворачивании приложения.
    } finally {
      _changingZoom = false;
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Text('Съёмка маркировки'),
        actions: [
          TextButton(
            onPressed: _takingPicture
                ? null
                : () => ExitConfirmationDialog.show(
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
      body: _buildBody(),
    );
  }

  Widget _buildBody() {
    if (_cameraError != null) {
      return Padding(
        padding: const EdgeInsets.all(24),
        child: Column(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            const Icon(
              Icons.no_photography_outlined,
              size: 48,
              color: AppColors.textSecondary,
            ),
            const SizedBox(height: 16),
            Text(
              _cameraError!,
              textAlign: TextAlign.center,
              style: AppTextStyles.body,
            ),
            const SizedBox(height: 16),
            ElevatedButton(
              onPressed: _initCamera,
              child: const Text('Повторить'),
            ),
          ],
        ),
      );
    }

    if (!_isCameraInitialized) {
      return const Center(child: CircularProgressIndicator());
    }

    return Padding(
      padding: const EdgeInsets.all(24),
      child: Column(
        children: [
          Text('Поместите одну маркировку в кадр', style: AppTextStyles.body),
          const SizedBox(height: 16),
          Expanded(
            child: Container(
              decoration: BoxDecoration(
                border: Border.all(color: AppColors.borderField),
                borderRadius: BorderRadius.circular(5),
              ),
              child: ClipRRect(
                borderRadius: BorderRadius.circular(5),
                child: GestureDetector(
                  onScaleStart: (_) => _baseZoomLevel = _currentZoomLevel,
                  onScaleUpdate: (d) {
                    if (_controller!.value.isInitialized) {
                      final z = (_baseZoomLevel * d.scale).clamp(
                        _minAvailableZoom,
                        _maxAvailableZoom,
                      );
                      _setZoom(z);
                    }
                  },
                  child: CameraPreview(_controller!),
                ),
              ),
            ),
          ),
          const SizedBox(height: 16),
          Container(
            width: double.infinity,
            padding: const EdgeInsets.all(16),
            decoration: BoxDecoration(
              color: AppColors.background,
              border: Border.all(color: AppColors.borderCard),
              borderRadius: BorderRadius.circular(5),
            ),
            child: Text(
              'Держите камеру ровно. Избегайте бликов на металле.',
              style: AppTextStyles.body,
            ),
          ),
          const SizedBox(height: 16),
          SizedBox(
            width: double.infinity,
            height: 56,
            child: ElevatedButton(
              onPressed: !_takingPicture ? _takePicture : null,
              child: Text(
                'Снять',
                style: AppTextStyles.button.copyWith(fontSize: 18),
              ),
            ),
          ),
          const SizedBox(height: 12),
          Text(
            'Весь текст должен быть резким и читаемым',
            style: AppTextStyles.caption,
          ),
        ],
      ),
    );
  }
}
