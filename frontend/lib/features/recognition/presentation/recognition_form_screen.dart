import 'dart:io';
import 'dart:math';
import 'dart:ui' as ui;
import 'package:material_ui/material_ui.dart';
import '../domain/recognition_result.dart';
import '../domain/field_class.dart';
import '../data/recognition_api.dart';
import '../../camera/presentation/camera_screen.dart';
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
  String? originalText;
  TextEditingController textController;
  List<List<double>> polygon;

  _EditableField({
    required this.fieldClassId,
    this.originalText,
    required String text,
    required this.polygon,
  }) : textController = TextEditingController(text: text);
}

class RecognitionFormScreen extends StatefulWidget {
  final String imagePath;
  final RecognitionResult result;

  const RecognitionFormScreen({
    super.key,
    required this.imagePath,
    required this.result,
  });

  @override
  State<RecognitionFormScreen> createState() => _RecognitionFormScreenState();
}

class _RecognitionFormScreenState extends State<RecognitionFormScreen> {
  late List<_EditableField> _fields;
  bool _isSaving = false;
  final _api = RecognitionApi();

  List<FieldClass> _availableClasses = [];
  int _unknownClassId = 3;
  bool _isLoadingClasses = true;

  double _realImageWidth = 1000;
  double _realImageHeight = 1000;

  @override
  void initState() {
    super.initState();
    _fields = widget.result.detectedFields
        .map((f) => _EditableField(
              fieldClassId: f.fieldClassId,
              originalText: f.suggestedText,
              text: f.suggestedText ?? '',
              polygon: f.polygon,
            ))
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
      if (mounted) {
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
          _realImageWidth = image.width.toDouble();
          _realImageHeight = image.height.toDouble();
        });
      }
    } catch (_) {}
  }

  @override
  void dispose() {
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

  bool _isValidPolygon(List<List<double>> polygon) {
    if (polygon.length < 3) return false;

    final w = widget.result.imageWidth.toDouble();
    final h = widget.result.imageHeight.toDouble();
    for (final p in polygon) {
      if (p.length < 2) return false;
      if (!p[0].isFinite || !p[1].isFinite) return false;
      if (p[0] < 0 || p[0] > w) return false;
      if (p[1] < 0 || p[1] > h) return false;
    }

    double area = 0;
    for (int i = 0; i < polygon.length; i++) {
      final a = polygon[i];
      final b = polygon[(i + 1) % polygon.length];
      area += a[0] * b[1] - b[0] * a[1];
    }
    if ((area / 2).abs() < 1.0) return false;

    for (int i = 0; i < polygon.length; i++) {
      for (int j = i + 1; j < polygon.length; j++) {
        if (j == i + 1) continue;
        if (i == 0 && j == polygon.length - 1) continue;
        if (_segmentsIntersect(
          polygon[i],
          polygon[(i + 1) % polygon.length],
          polygon[j],
          polygon[(j + 1) % polygon.length],
        )) {
          return false;
        }
      }
    }
    return true;
  }

  double _cross(List<double> a, List<double> b, List<double> c) =>
      (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);

  bool _onSegment(List<double> a, List<double> b, List<double> c) =>
      c[0] >= min(a[0], b[0]) &&
      c[0] <= max(a[0], b[0]) &&
      c[1] >= min(a[1], b[1]) &&
      c[1] <= max(a[1], b[1]);

  bool _segmentsIntersect(
      List<double> p1, List<double> p2, List<double> p3, List<double> p4) {
    final d1 = _cross(p3, p4, p1);
    final d2 = _cross(p3, p4, p2);
    final d3 = _cross(p1, p2, p3);
    final d4 = _cross(p1, p2, p4);

    if (((d1 > 0 && d2 < 0) || (d1 < 0 && d2 > 0)) &&
        ((d3 > 0 && d4 < 0) || (d3 < 0 && d4 > 0))) {
      return true;
    }
    if (d1 == 0 && _onSegment(p3, p4, p1)) return true;
    if (d2 == 0 && _onSegment(p3, p4, p2)) return true;
    if (d3 == 0 && _onSegment(p1, p2, p3)) return true;
    if (d4 == 0 && _onSegment(p1, p2, p4)) return true;
    return false;
  }

  Future<void> _showClassSelectionDialog(int index) async {
    if (_isLoadingClasses) return;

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
      if (f.textController.text.trim().isEmpty) {
        ErrorModal.show(
          context,
          title: 'Проверка данных',
          message: 'Поле ${i + 1}: заполните текст.',
          onBack: () => Navigator.pop(context),
        );
        return;
      }
      if (!_isValidPolygon(f.polygon)) {
        ErrorModal.show(
          context,
          title: 'Проверка данных',
          message: 'Поле ${i + 1}: некорректная область. Область должна '
              'содержать не менее 3 точек, не иметь самопересечений, '
              'ненулевой площади и не выходить за границы изображения.',
          onBack: () => Navigator.pop(context),
        );
        return;
      }
    }

    setState(() => _isSaving = true);
    final verified = _fields
        .map((f) => {
              'field_class_id': f.fieldClassId,
              'confirmed_text': f.textController.text.trim(),
              'polygon': f.polygon,
            })
        .toList();

    try {
      await _api.confirmResult(widget.result.recognitionId, verified);
      if (!mounted) return;
      setState(() => _isSaving = false);
      Navigator.pushAndRemoveUntil(
        context,
        MaterialPageRoute(
            builder: (_) => const CameraScreen(showSuccessMessage: true)),
        (_) => false,
      );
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
    switch (e.code) {
      case ApiException.resultAlreadyConfirmed:
        ErrorModal.show(
          context,
          title: 'Результат уже подтверждён',
          message: 'Под этим распознаванием уже сохранены другие данные. '
              'Выполните повторное распознавание.',
          onBack: () => Navigator.pop(context),
        );
        break;
      case ApiException.recognitionNotFound:
        ErrorModal.show(
          context,
          title: 'Операция устарела',
          message: 'Временный контекст распознавания истёк. '
              'Требуется повторная съёмка.',
          onBack: () {
            Navigator.pop(context);
            Navigator.pushAndRemoveUntil(
              context,
              MaterialPageRoute(builder: (_) => const CameraScreen()),
              (_) => false,
            );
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
      case ApiException.networkNotAllowed:
        ErrorModal.show(
          context,
          title: 'Сеть не разрешена',
          message: 'Подключение из неразрешённой сети. '
              'Используйте сеть предприятия.',
          onBack: () => Navigator.pop(context),
        );
        break;
      case ApiException.dbUnavailable:
      case ApiException.storageUnavailable:
      case ApiException.saveFailed:
      case ApiException.networkError:
      case ApiException.networkTimeout:
        _showSaveError();
        break;
      default:
        _showSaveError();
    }
  }

  void _showSaveError() {
    ErrorModal.show(
      context,
      title: 'Ошибка сохранения',
      message: 'Не удалось сохранить данные. Проверьте связь с сервером.\n'
          'Все введенные данные сохранены.',
      onRetry: () {
        Navigator.pop(context);
        _confirm();
      },
      backButtonText: 'К форме',
    );
  }

  Future<void> _addField() async {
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
    if (newPolygon == null || newPolygon.length < 3) return;

    setState(() => _fields.add(_EditableField(
          fieldClassId: _unknownClassId,
          text: '',
          polygon: newPolygon,
        )));
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        leading: IconButton(
          icon: const Icon(Icons.arrow_back_ios, size: 18),
          onPressed: () => Navigator.pop(context),
        ),
        title: const Text('Проверка полей'),
        actions: [
          if (_isLoadingClasses)
            const Padding(
              padding: EdgeInsets.only(right: 8),
              child: Center(
                child: SizedBox(
                  width: 16,
                  height: 16,
                  child: CircularProgressIndicator(strokeWidth: 2),
                ),
              ),
            ),
          TextButton(
            onPressed: _showLogout,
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
          Container(
            constraints: const BoxConstraints(maxHeight: 180),
            padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
            child: _fields.isEmpty
                ? Center(
                    child: Text('Нет распознанных полей',
                        style: AppTextStyles.caption),
                  )
                : ListView.builder(
                    itemCount: _fields.length,
                    itemBuilder: (context, index) {
                      final field = _fields[index];
                      final scaleX =
                          _realImageWidth / widget.result.imageWidth;
                      final scaleY =
                          _realImageHeight / widget.result.imageHeight;
                      return Padding(
                        padding: const EdgeInsets.only(bottom: 6.0),
                        child: Row(
                          crossAxisAlignment: CrossAxisAlignment.center,
                          children: [
                            Text(
                              (index + 1).toString().padLeft(2, '0'),
                              style: AppTextStyles.label
                                  .copyWith(fontWeight: FontWeight.w700),
                            ),
                            const SizedBox(width: 8),
                            Expanded(
                              child: _CroppedImageWidget(
                                imagePath: widget.imagePath,
                                polygon: field.polygon,
                                scaleX: scaleX,
                                scaleY: scaleY,
                                height: 45,
                              ),
                            ),
                          ],
                        ),
                      );
                    },
                  ),
          ),
          const Divider(),
          Padding(
            padding:
                const EdgeInsets.symmetric(horizontal: 16.0, vertical: 12.0),
            child: Align(
              alignment: Alignment.centerLeft,
              child: Text(
                'Сверьте текст и классы полей с маркировкой на детали.',
                style: AppTextStyles.caption,
              ),
            ),
          ),
          Theme(
            data: Theme.of(context).copyWith(dividerColor: Colors.transparent),
            child: ExpansionTile(
              tilePadding: const EdgeInsets.symmetric(horizontal: 16.0),
              title: Text(
                'Исходный результат — только чтение',
                style: AppTextStyles.caption,
              ),
              children: widget.result.detectedFields
                  .map((f) => ListTile(
                        dense: true,
                        title: Text(
                          f.suggestedText ?? 'Не распознано',
                          style: AppTextStyles.body,
                        ),
                      ))
                  .toList(),
            ),
          ),
          Expanded(
            child: ListView.builder(
              itemCount: _fields.length,
              itemBuilder: (context, index) {
                final field = _fields[index];
                final className = _availableClasses
                    .firstWhere(
                      (c) => c.id == field.fieldClassId,
                      orElse: () =>
                          FieldClass(id: _unknownClassId, name: 'Неизвестный'),
                    )
                    .name;

                return FieldCard(
                  index: index,
                  className: className,
                  textController: field.textController,
                  isSaving: _isSaving,
                  onClassTap: () => _showClassSelectionDialog(index),
                  onAreaTap: () async {
                    final newPolygon = await showDialog<List<List<double>>>(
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
                    if (newPolygon != null) {
                      setState(() => field.polygon = newPolygon);
                    }
                  },
                  onDeleteTap: () {
                    setState(() {
                      field.textController.dispose();
                      _fields.removeAt(index);
                    });
                  },
                );
              },
            ),
          ),
          Align(
            alignment: Alignment.centerLeft,
            child: Padding(
              padding: const EdgeInsets.only(left: 16.0, bottom: 8.0),
              child: TextButton.icon(
                onPressed: _isSaving ? null : _addField,
                icon: const Icon(Icons.add, size: 16),
                label: const Text('Добавить поле'),
                style: TextButton.styleFrom(
                  foregroundColor: AppColors.textSecondary,
                  textStyle: AppTextStyles.caption,
                  padding: EdgeInsets.zero,
                  minimumSize: const Size(0, 0),
                  tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                ),
              ),
            ),
          ),
        ],
      ),
      bottomNavigationBar: SafeArea(
        child: Padding(
          padding: const EdgeInsets.all(16.0),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              Row(
                children: [
                  Expanded(
                    child: SizedBox(
                      height: 48,
                      child: ElevatedButton(
                        onPressed: _isSaving ? null : _confirm,
                        child: _isSaving
                            ? const SizedBox(
                                height: 20,
                                width: 20,
                                child: CircularProgressIndicator(
                                  strokeWidth: 2,
                                  color: AppColors.textOnPrimary,
                                ),
                              )
                            : const Text('Подтвердить'),
                      ),
                    ),
                  ),
                  const SizedBox(width: 16),
                  Expanded(
                    child: SizedBox(
                      height: 48,
                      child: OutlinedButton(
                        onPressed: () => Navigator.pop(context),
                        child: const Text('Переснять'),
                      ),
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 12),
              Text(
                'Сохранение выполняется только после подтверждения',
                style: AppTextStyles.caption.copyWith(fontSize: 11),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

// ============================================================================
// ДИАЛОГ ВЫБОРА КЛАССА С ПОИСКОМ
// ============================================================================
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
          Text('Поле ${widget.fieldIndex + 1}',
              style: AppTextStyles.caption),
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
                              .map((c) => RadioListTile<int>(
                                    title: Text(c.name,
                                        style: AppTextStyles.body),
                                    value: c.id,
                                    activeColor: AppColors.primary,
                                  ))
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
class _CroppedImageWidget extends StatefulWidget {
  final String imagePath;
  final List<List<double>> polygon;
  final double scaleX;
  final double scaleY;
  final double height;

  const _CroppedImageWidget({
    required this.imagePath,
    required this.polygon,
    required this.scaleX,
    required this.scaleY,
    required this.height,
  });

  @override
  State<_CroppedImageWidget> createState() => _CroppedImageWidgetState();
}

class _CroppedImageWidgetState extends State<_CroppedImageWidget> {
  ui.Image? _image;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final bytes = await File(widget.imagePath).readAsBytes();
      final image = await decodeImageFromList(bytes);
      if (mounted) setState(() => _image = image);
    } catch (_) {}
  }

  @override
  Widget build(BuildContext context) {
    if (_image == null || widget.polygon.isEmpty) {
      return Container(
        height: widget.height,
        decoration: BoxDecoration(
          border: Border.all(color: AppColors.borderCard),
          color: AppColors.background,
          borderRadius: BorderRadius.circular(5),
        ),
      );
    }

    final minX = widget.polygon.map((p) => p[0]).reduce(min) * widget.scaleX;
    final maxX = widget.polygon.map((p) => p[0]).reduce(max) * widget.scaleX;
    final minY = widget.polygon.map((p) => p[1]).reduce(min) * widget.scaleY;
    final maxY = widget.polygon.map((p) => p[1]).reduce(max) * widget.scaleY;

    final w = maxX - minX;
    final h = maxY - minY;

    if (w <= 0 || h <= 0) {
      return Container(
        height: widget.height,
        decoration: BoxDecoration(
          border: Border.all(color: AppColors.borderCard),
          borderRadius: BorderRadius.circular(5),
        ),
      );
    }

    final boxWidth = widget.height * (w / h);

    return Container(
      height: widget.height,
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
            image: _image!,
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