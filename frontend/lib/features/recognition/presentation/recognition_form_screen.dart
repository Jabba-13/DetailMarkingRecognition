import 'dart:io';
import 'dart:math';
import 'dart:ui' as ui;

import 'package:material_ui/material_ui.dart';

import '../domain/recognition_result.dart';
import '../domain/field_class.dart';
import '../data/recognition_api.dart';
import '../../auth/presentation/logout_service.dart';
import '../../../core/network/api_exception.dart';
import '../../../core/theme/app_colors.dart';
import '../../../core/theme/app_text_styles.dart';
import '../../../core/widgets/error_modal.dart';
import '../../../features/recognition/presentation/widgets/exit_confirmation_dialog.dart';
import 'widgets/field_card.dart';
import 'marking_modal_screen.dart';

class _EditableField {
  int fieldClassId;
  TextEditingController textController;
  List<List<double>> polygon;

  _EditableField({
    required this.fieldClassId,
    required String text,
    required this.polygon,
  }) : textController = TextEditingController(text: text);
}

class RecognitionFormScreen extends StatefulWidget {
  final String imagePath;
  final RecognitionResult result;
  final RecognitionApi? api;

  const RecognitionFormScreen({
    super.key,
    required this.imagePath,
    required this.result,
    this.api,
  });

  @override
  State<RecognitionFormScreen> createState() => _RecognitionFormScreenState();
}

class _RecognitionFormScreenState extends State<RecognitionFormScreen> {
  late List<_EditableField> _fields;
  bool _isSaving = false;
  late final _api = widget.api ?? RecognitionApi();

  List<FieldClass> _availableClasses = [];
  int? _unknownClassId;
  ui.Image? _sourceImage;
  bool _isLoadingClasses = true;

  double _realImageWidth = 1000;
  double _realImageHeight = 1000;

  @override
  void initState() {
    super.initState();
    _fields = widget.result.detectedFields
        .map(
          (f) => _EditableField(
            fieldClassId: f.fieldClassId,
            text: f.suggestedText ?? '',
            polygon: f.polygon.map((point) => List<double>.of(point)).toList(),
          ),
        )
        .toList();
    _loadRealImageSize();
    _loadClasses();
  }

  Future<void> _loadClasses() async {
    setState(() => _isLoadingClasses = true);
    try {
      final resp = await _api.fetchFieldClasses();
      if (mounted) {
        setState(() {
          _availableClasses = resp.items;
          _unknownClassId = resp.unknownClassId;
          _isLoadingClasses = false;
        });
      }
    } on ApiException catch (e) {
      if (mounted && !e.isSessionError) {
        setState(() => _isLoadingClasses = false);
        ErrorModal.show(
          context,
          title: 'Не удалось загрузить классы полей',
          message: e.message,
          onRetry: () {
            Navigator.pop(context);
            _loadClasses();
          },
          backButtonText: 'К форме',
        );
      }
    }
  }

  Future<void> _loadRealImageSize() async {
    try {
      final bytes = await File(widget.imagePath).readAsBytes();
      final image = await decodeImageFromList(bytes);
      if (mounted) {
        setState(() {
          _sourceImage = image;
          _realImageWidth = image.width.toDouble();
          _realImageHeight = image.height.toDouble();
        });
      } else {
        image.dispose();
      }
    } catch (_) {}
  }

  @override
  void dispose() {
    _sourceImage?.dispose();
    for (final f in _fields) {
      f.textController.dispose();
    }
    super.dispose();
  }

  void _showLogout() {
    ExitConfirmationDialog.show(
      context,
      onConfirm: () => LogoutService.perform(context),
    );
  }

  bool _isValidPolygon(List<List<double>> polygon) => isValidPolygon(
    polygon,
    widget.result.imageWidth.toDouble(),
    widget.result.imageHeight.toDouble(),
  );

  Future<void> _showClassSelectionDialog(int index) async {
    if (_isLoadingClasses || _isSaving || _availableClasses.isEmpty) return;

    final result = await showDialog<int>(
      context: context,
      builder: (_) => _ClassSelectionDialog(
        fieldIndex: index,
        classes: _availableClasses,
        currentClassId: _fields[index].fieldClassId,
      ),
    );
    if (result != null && mounted) {
      setState(() => _fields[index].fieldClassId = result);
    }
  }

  Future<void> _confirm() async {
    if (_isSaving || _isLoadingClasses || _availableClasses.isEmpty) return;
    if (_fields.isEmpty) {
      ErrorModal.show(
        context,
        title: 'Проверка данных',
        message: 'Добавьте хотя бы одно поле.',
        onBack: () => Navigator.pop(context),
      );
      return;
    }
    for (int i = 0; i < _fields.length; i++) {
      final f = _fields[i];
      if (f.textController.text.trim().isEmpty ||
          f.textController.text.length > 4096) {
        ErrorModal.show(
          context,
          title: 'Проверка данных',
          message: 'Поле ${i + 1}: введите от 1 до 4096 символов.',
          onBack: () => Navigator.pop(context),
        );
        return;
      }
      if (!_isValidPolygon(f.polygon)) {
        ErrorModal.show(
          context,
          title: 'Проверка данных',
          message:
              'Поле ${i + 1}: некорректная область. Область должна '
              'содержать не менее 3 точек, не иметь самопересечений, '
              'ненулевой площади и не выходить за границы изображения.',
          onBack: () => Navigator.pop(context),
        );
        return;
      }
    }

    setState(() => _isSaving = true);
    final verified = _fields
        .map(
          (f) => {
            'field_class_id': f.fieldClassId,
            'confirmed_text': f.textController.text,
            'polygon': f.polygon,
          },
        )
        .toList();

    try {
      await _api.confirmResult(widget.result.recognitionId, verified);
      if (!mounted) return;
      setState(() => _isSaving = false);
      Navigator.pop(context, true);
    } on ApiException catch (e) {
      if (!mounted) return;
      setState(() => _isSaving = false);
      _handleConfirmError(e);
    } catch (e) {
      if (!mounted) return;
      setState(() => _isSaving = false);
      _showSaveError();
    }
  }

  void _handleConfirmError(ApiException e) {
    if (e.isSessionError) return;
    switch (e.code) {
      case ApiException.resultAlreadyConfirmed:
        ErrorModal.show(
          context,
          title: 'Результат уже подтверждён',
          message:
              'Под этим распознаванием уже сохранены другие данные. '
              'Выполните повторное распознавание.',
          onBack: () => Navigator.pop(context),
        );
        break;
      case ApiException.recognitionNotFound:
        ErrorModal.show(
          context,
          title: 'Операция устарела',
          message:
              'Временный контекст распознавания истёк. '
              'Требуется повторная съёмка.',
          onBack: () {
            Navigator.pop(context);
            Navigator.pop(context, false);
          },
        );
        break;
      case ApiException.validationError:
        ErrorModal.show(
          context,
          title: 'Ошибка проверки данных',
          message: e.message,
          onBack: () => Navigator.pop(context),
        );
        break;
      default:
        _showSaveError(e.code);
    }
  }

  void _showSaveError([String? code]) {
    final title = switch (code) {
      ApiException.dbUnavailable => 'База данных недоступна',
      ApiException.storageUnavailable => 'Хранилище фотографий недоступно',
      ApiException.networkError || ApiException.networkTimeout =>
        'Нет связи с сервером',
      _ => 'Ошибка сохранения',
    };
    ErrorModal.show(
      context,
      title: title,
      message: 'Введённые данные остались в форме. Повторите сохранение.',
      onRetry: () {
        Navigator.pop(context);
        _confirm();
      },
      backButtonText: 'К форме',
    );
  }

  Future<void> _addField() async {
    if (_isSaving ||
        _isLoadingClasses ||
        _unknownClassId == null ||
        _availableClasses.isEmpty ||
        _fields.length >= 200)
      return;
    final newPolygon = await showDialog<List<List<double>>>(
      context: context,
      barrierDismissible: false,
      builder: (_) => MarkingModalScreen(
        fieldIndex: -1,
        imagePath: widget.imagePath,
        initialPolygon: const [],
        imageWidth: widget.result.imageWidth.toDouble(),
        imageHeight: widget.result.imageHeight.toDouble(),
      ),
    );
    if (!mounted || newPolygon == null || newPolygon.length < 3) return;

    setState(
      () => _fields.add(
        _EditableField(
          fieldClassId: _unknownClassId!,
          text: '',
          polygon: newPolygon,
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final classesReady = !_isLoadingClasses && _availableClasses.isNotEmpty;
    return PopScope(
      canPop: !_isSaving,
      child: Scaffold(
        appBar: AppBar(
          leading: IconButton(
            icon: const Icon(Icons.arrow_back_ios, size: 18),
            onPressed: _isSaving ? null : () => Navigator.pop(context),
          ),
          title: const Text('Проверка полей'),
          actions: [
            TextButton(
              onPressed: _isSaving ? null : _showLogout,
              child: const Text('Выход'),
            ),
          ],
        ),
        body: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            Text(
              'Сверьте текст и классы полей с маркировкой на детали.',
              style: AppTextStyles.caption,
            ),
            const SizedBox(height: 8),
            ExpansionTile(
              tilePadding: EdgeInsets.zero,
              title: Text(
                'Исходный результат — только чтение',
                style: AppTextStyles.caption,
              ),
              children: widget.result.detectedFields
                  .map(
                    (field) => ListTile(
                      dense: true,
                      title: Text(field.suggestedText ?? 'Не распознано'),
                    ),
                  )
                  .toList(),
            ),
            if (_isLoadingClasses) const LinearProgressIndicator(),
            if (!_isLoadingClasses && !classesReady)
              TextButton.icon(
                onPressed: _loadClasses,
                icon: const Icon(Icons.refresh),
                label: const Text('Загрузить классы полей'),
              ),
            if (_fields.isEmpty)
              const Padding(
                padding: EdgeInsets.all(16),
                child: Text('Добавьте хотя бы одно поле'),
              ),
            for (var index = 0; index < _fields.length; index++) ...[
              _CroppedImageWidget(
                image: _sourceImage,
                polygon: _fields[index].polygon,
                scaleX: _realImageWidth / widget.result.imageWidth,
                scaleY: _realImageHeight / widget.result.imageHeight,
                height: 45,
              ),
              _buildField(index, classesReady),
              const SizedBox(height: 12),
            ],
            TextButton.icon(
              onPressed: !_isSaving && classesReady && _fields.length < 200
                  ? _addField
                  : null,
              icon: const Icon(Icons.add),
              label: const Text('Добавить поле'),
            ),
          ],
        ),
        bottomNavigationBar: SafeArea(
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: ElevatedButton(
              onPressed: !_isSaving && classesReady ? _confirm : null,
              child: _isSaving
                  ? const SizedBox(
                      width: 20,
                      height: 20,
                      child: CircularProgressIndicator(strokeWidth: 2),
                    )
                  : const Text('Подтвердить и сохранить'),
            ),
          ),
        ),
      ),
    );
  }

  Widget _buildField(int index, bool classesReady) {
    final field = _fields[index];
    final className = _availableClasses
        .firstWhere(
          (value) => value.id == field.fieldClassId,
          orElse: () => FieldClass(
            id: field.fieldClassId,
            name: 'Класс ${field.fieldClassId}',
          ),
        )
        .name;
    return FieldCard(
      index: index,
      className: className,
      textController: field.textController,
      isSaving: _isSaving || !classesReady,
      onClassTap: () => _showClassSelectionDialog(index),
      onAreaTap: () async {
        final polygon = await showDialog<List<List<double>>>(
          context: context,
          barrierDismissible: false,
          builder: (_) => MarkingModalScreen(
            fieldIndex: index,
            imagePath: widget.imagePath,
            initialPolygon: field.polygon,
            imageWidth: widget.result.imageWidth.toDouble(),
            imageHeight: widget.result.imageHeight.toDouble(),
          ),
        );
        if (mounted && polygon != null) setState(() => field.polygon = polygon);
      },
      onDeleteTap: () => setState(() {
        field.textController.dispose();
        _fields.removeAt(index);
      }),
    );
  }
}

class _ClassSelectionDialog extends StatefulWidget {
  final int fieldIndex;
  final List<FieldClass> classes;
  final int currentClassId;

  const _ClassSelectionDialog({
    required this.fieldIndex,
    required this.classes,
    required this.currentClassId,
  });

  @override
  State<_ClassSelectionDialog> createState() => _ClassSelectionDialogState();
}

class _ClassSelectionDialogState extends State<_ClassSelectionDialog> {
  final _searchController = TextEditingController();

  @override
  void dispose() {
    _searchController.dispose();
    super.dispose();
  }

  List<FieldClass> get _filtered {
    final q = _searchController.text.trim().toLowerCase();
    if (q.isEmpty) return widget.classes;
    return widget.classes
        .where((c) => c.name.toLowerCase().contains(q))
        .toList();
  }

  @override
  Widget build(BuildContext context) {
    final showSearch = widget.classes.length > 6;
    final filtered = _filtered;

    return AlertDialog(
      title: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: [
              Expanded(child: Text('Класс поля', style: AppTextStyles.h2)),
              IconButton(
                padding: EdgeInsets.zero,
                constraints: const BoxConstraints(),
                icon: const Icon(Icons.close),
                onPressed: () => Navigator.pop(context),
              ),
            ],
          ),
          Text('Поле ${widget.fieldIndex + 1}', style: AppTextStyles.caption),
        ],
      ),
      content: SizedBox(
        width: double.maxFinite,
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            if (showSearch)
              Padding(
                padding: const EdgeInsets.only(bottom: 8),
                child: TextField(
                  controller: _searchController,
                  decoration: const InputDecoration(
                    isDense: true,
                    hintText: 'Поиск класса',
                    prefixIcon: Icon(Icons.search, size: 18),
                  ),
                  onChanged: (_) => setState(() {}),
                ),
              ),
            Flexible(
              child: SingleChildScrollView(
                child: filtered.isEmpty
                    ? Padding(
                        padding: const EdgeInsets.all(16),
                        child: Text(
                          'Ничего не найдено',
                          style: AppTextStyles.caption,
                        ),
                      )
                    : RadioGroup<int>(
                        groupValue: widget.currentClassId,
                        onChanged: (v) {
                          if (v != null) Navigator.pop(context, v);
                        },
                        child: Column(
                          mainAxisSize: MainAxisSize.min,
                          children: filtered
                              .map(
                                (c) => RadioListTile<int>(
                                  title: Text(
                                    c.name,
                                    style: AppTextStyles.body,
                                  ),
                                  value: c.id,
                                  activeColor: AppColors.primary,
                                ),
                              )
                              .toList(),
                        ),
                      ),
              ),
            ),
          ],
        ),
      ),
      actions: [
        SizedBox(
          width: double.infinity,
          child: OutlinedButton(
            onPressed: () => Navigator.pop(context),
            child: const Text('Отмена'),
          ),
        ),
      ],
    );
  }
}

// ============================================================================
// ВИДЖЕТ ДЛЯ ТОЧНОГО КРОПА
// ============================================================================
class _CroppedImageWidget extends StatelessWidget {
  final ui.Image? image;
  final List<List<double>> polygon;
  final double scaleX;
  final double scaleY;
  final double height;

  const _CroppedImageWidget({
    required this.image,
    required this.polygon,
    required this.scaleX,
    required this.scaleY,
    required this.height,
  });

  @override
  Widget build(BuildContext context) {
    if (image == null || polygon.isEmpty) {
      return Container(
        height: height,
        decoration: BoxDecoration(
          border: Border.all(color: AppColors.borderCard),
          color: AppColors.background,
          borderRadius: BorderRadius.circular(5),
        ),
      );
    }

    final minX = polygon.map((p) => p[0]).reduce(min) * scaleX;
    final maxX = polygon.map((p) => p[0]).reduce(max) * scaleX;
    final minY = polygon.map((p) => p[1]).reduce(min) * scaleY;
    final maxY = polygon.map((p) => p[1]).reduce(max) * scaleY;

    final w = maxX - minX;
    final h = maxY - minY;

    if (w <= 0 || h <= 0) {
      return Container(
        height: height,
        decoration: BoxDecoration(
          border: Border.all(color: AppColors.borderCard),
          borderRadius: BorderRadius.circular(5),
        ),
      );
    }

    final boxWidth = height * (w / h);

    return Container(
      height: height,
      width: boxWidth,
      decoration: BoxDecoration(
        border: Border.all(color: AppColors.borderField),
        color: AppColors.surface,
        borderRadius: BorderRadius.circular(5),
      ),
      child: ClipRRect(
        borderRadius: BorderRadius.circular(5),
        child: CustomPaint(
          painter: _CropPainter(
            image: image!,
            srcRect: Rect.fromLTRB(minX, minY, maxX, maxY),
          ),
        ),
      ),
    );
  }
}

class _CropPainter extends CustomPainter {
  final ui.Image image;
  final Rect srcRect;

  _CropPainter({required this.image, required this.srcRect});

  @override
  void paint(Canvas canvas, Size size) {
    final dst = Rect.fromLTWH(0, 0, size.width, size.height);
    canvas.drawImageRect(
      image,
      srcRect,
      dst,
      Paint()..filterQuality = FilterQuality.high,
    );
  }

  @override
  bool shouldRepaint(covariant _CropPainter old) =>
      old.srcRect != srcRect || old.image != image;
}
