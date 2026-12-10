import 'package:material_ui/material_ui.dart';
import 'package:camera/camera.dart';
import '../../auth/presentation/logout_service.dart';
import '../../../core/theme/app_colors.dart';
import '../../../core/theme/app_text_styles.dart';
import 'photo_preview_screen.dart';
import '../../../features/recognition/presentation/widgets/exit_confirmation_dialog.dart';

class CameraScreen extends StatefulWidget {
  final bool showSuccessMessage;
  const CameraScreen({super.key, this.showSuccessMessage = false});

  @override
  State<CameraScreen> createState() => _CameraScreenState();
}

class _CameraScreenState extends State<CameraScreen> {
  CameraController? _controller;
  bool _isCameraInitialized = false;
  bool _isFabVisible = true;
  String? _cameraError;

  double _currentZoomLevel = 1.0;
  double _baseZoomLevel = 1.0;
  double _minAvailableZoom = 1.0;
  double _maxAvailableZoom = 1.0;

  @override
  void initState() {
    super.initState();
    Future.delayed(const Duration(milliseconds: 500), _initCamera);

    if (widget.showSuccessMessage) {
      _isFabVisible = false;
      WidgetsBinding.instance.addPostFrameCallback((_) {
        ScaffoldMessenger.of(context)
            .showSnackBar(const SnackBar(
              content: Text('Результат успешно сохранен!'),
              backgroundColor: AppColors.success,
              behavior: SnackBarBehavior.floating,
              duration: Duration(seconds: 2),
            ))
            .closed
            .then((_) {
          if (mounted) setState(() => _isFabVisible = true);
        });
      });
    }
  }

  Future<void> _initCamera() async {
    setState(() => _cameraError = null);
    try {
      final cameras = await availableCameras();
      if (cameras.isEmpty) throw 'Камеры не обнаружены';

      final back = cameras.firstWhere(
        (c) => c.lensDirection == CameraLensDirection.back,
        orElse: () => cameras.first,
      );

      _controller =
          CameraController(back, ResolutionPreset.max, enableAudio: false);
      await _controller!.initialize();
      _minAvailableZoom = await _controller!.getMinZoomLevel();
      _maxAvailableZoom = await _controller!.getMaxZoomLevel();

      if (mounted) setState(() => _isCameraInitialized = true);
    } catch (e) {
      if (mounted) {
        setState(() {
          _isCameraInitialized = false;
          _cameraError = 'Не удалось получить доступ к камере: $e';
        });
      }
    }
  }

  @override
  void dispose() {
    _controller?.dispose();
    super.dispose();
  }

  Future<void> _takePicture() async {
    if (_controller == null || !_controller!.value.isInitialized) return;
    try {
      final picture = await _controller!.takePicture();
      await _controller!.pausePreview();
      if (mounted) {
        await Navigator.push(
          context,
          MaterialPageRoute(
            builder: (_) => PhotoPreviewScreen(imagePath: picture.path),
          ),
        );
        await _controller!.resumePreview();
      }
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(
          content: Text('Не удалось сделать снимок: $e'),
          backgroundColor: AppColors.error,
        ));
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Text('Съёмка маркировки'),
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
            const Icon(Icons.no_photography_outlined,
                size: 48, color: AppColors.textSecondary),
            const SizedBox(height: 16),
            Text(_cameraError!,
                textAlign: TextAlign.center, style: AppTextStyles.body),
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
          Text('Поместите одну маркировку в кадр',
              style: AppTextStyles.body),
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
                      final z = (_baseZoomLevel * d.scale)
                          .clamp(_minAvailableZoom, _maxAvailableZoom);
                      _controller!.setZoomLevel(z);
                      _currentZoomLevel = z;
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
              onPressed: _isFabVisible ? _takePicture : null,
              child: Text('Снять',
                  style: AppTextStyles.button.copyWith(fontSize: 18)),
            ),
          ),
          const SizedBox(height: 12),
          Text('Весь текст должен быть резким и читаемым',
              style: AppTextStyles.caption),
        ],
      ),
    );
  }
}