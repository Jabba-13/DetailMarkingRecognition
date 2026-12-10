import 'dart:io';
import 'dart:math';
import 'package:material_ui/material_ui.dart';

enum DragType { none, topLeft, topRight, bottomLeft, bottomRight, body }

class MarkingModalScreen extends StatefulWidget {
  final int fieldIndex;
  final String imagePath;
  final List<List<double>> initialPolygon;
  final double imageWidth;
  final double imageHeight;

  const MarkingModalScreen({
    super.key,
    required this.fieldIndex,
    required this.imagePath,
    required this.initialPolygon,
    required this.imageWidth,
    required this.imageHeight,
  });

  @override
  State<MarkingModalScreen> createState() => _MarkingModalScreenState();
}

class _MarkingModalScreenState extends State<MarkingModalScreen> {
  Rect? _box;
  DragType _dragType = DragType.none;

  double _realImageWidth = 1000;
  double _realImageHeight = 1000;
  bool _isLoading = true;
  String? _loadError;

  @override
  void initState() {
    super.initState();
    _loadImageDimensions();
  }

  Future<void> _loadImageDimensions() async {
    try {
      final bytes = await File(widget.imagePath).readAsBytes();
      final image = await decodeImageFromList(bytes);
      _realImageWidth = image.width.toDouble();
      _realImageHeight = image.height.toDouble();
      _box = _boxFromInitialPolygon();
    } catch (e) {
      _loadError = 'Не удалось открыть изображение: $e';
    } finally {
      if (mounted) setState(() => _isLoading = false);
    }
  }

  Rect _boxFromInitialPolygon() {
    final points = widget.initialPolygon;
    if (points.isEmpty) {
      return Rect.fromLTRB(
        _realImageWidth * 0.1,
        _realImageHeight * 0.1,
        _realImageWidth * 0.5,
        _realImageHeight * 0.5,
      );
    }
    final scaleX = _realImageWidth / widget.imageWidth;
    final scaleY = _realImageHeight / widget.imageHeight;

    return Rect.fromLTRB(
      points.map((p) => p[0]).reduce(min).clamp(0.0, widget.imageWidth) * scaleX,
      points.map((p) => p[1]).reduce(min).clamp(0.0, widget.imageHeight) * scaleY,
      points.map((p) => p[0]).reduce(max).clamp(0.0, widget.imageWidth) * scaleX,
      points.map((p) => p[1]).reduce(max).clamp(0.0, widget.imageHeight) * scaleY,
    );
  }

  void _reset() {
    setState(() {
      _box = _boxFromInitialPolygon();
      _dragType = DragType.none;
    });
  }

  void _apply() {
    if (_box == null) {
      Navigator.pop(context);
      return;
    }

    final scaleX = widget.imageWidth / _realImageWidth;
    final scaleY = widget.imageHeight / _realImageHeight;

    final result = [
      [_box!.left * scaleX, _box!.top * scaleY],
      [_box!.right * scaleX, _box!.top * scaleY],
      [_box!.right * scaleX, _box!.bottom * scaleY],
      [_box!.left * scaleX, _box!.bottom * scaleY],
    ];
    Navigator.pop(context, result);
  }

  String get _title => widget.fieldIndex < 0
      ? 'Область нового поля'
      : 'Область поля ${widget.fieldIndex + 1}';

  @override
  Widget build(BuildContext context) {
    return Dialog(
      backgroundColor: Colors.transparent,
      insetPadding: const EdgeInsets.all(16),
      child: Container(
        decoration: BoxDecoration(
          color: Colors.white,
          borderRadius: BorderRadius.circular(8),
        ),
        child: _buildContent(),
      ),
    );
  }

  Widget _buildContent() {
    if (_isLoading) {
      return const SizedBox(
        height: 300,
        child: Center(child: CircularProgressIndicator()),
      );
    }
    if (_loadError != null) {
      return Padding(
        padding: const EdgeInsets.all(24),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const Icon(Icons.broken_image_outlined, size: 48, color: Colors.black38),
            const SizedBox(height: 16),
            Text(_loadError!, textAlign: TextAlign.center),
            const SizedBox(height: 16),
            SizedBox(
              width: double.infinity,
              child: OutlinedButton(
                onPressed: () => Navigator.pop(context),
                style: OutlinedButton.styleFrom(
                  side: const BorderSide(color: Colors.black26),
                ),
                child: const Text('Закрыть', style: TextStyle(color: Colors.black)),
              ),
            ),
          ],
        ),
      );
    }

    return Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 16, 16, 0),
          child: Row(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: [
              Expanded(
                child: Text(
                  _title,
                  style: const TextStyle(
                    fontWeight: FontWeight.bold,
                    fontSize: 18,
                  ),
                ),
              ),
              TextButton(
                onPressed: _reset,
                style: TextButton.styleFrom(
                  padding: const EdgeInsets.symmetric(horizontal: 8),
                  minimumSize: const Size(0, 0),
                  tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                ),
                child: const Text(
                  'Сбросить',
                  style: TextStyle(
                    fontSize: 13,
                    color: Colors.black87,
                    decoration: TextDecoration.underline,
                  ),
                ),
              ),
              const SizedBox(width: 8),
              IconButton(
                padding: EdgeInsets.zero,
                constraints: const BoxConstraints(),
                icon: const Icon(Icons.close),
                onPressed: () => Navigator.pop(context),
              ),
            ],
          ),
        ),
        const Padding(
          padding: EdgeInsets.symmetric(horizontal: 16.0, vertical: 8.0),
          child: Align(
            alignment: Alignment.centerLeft,
            child: Text(
              'Перетаскивайте рамку, чтобы выделить текст.',
              style: TextStyle(fontSize: 13),
            ),
          ),
        ),
        Expanded(
          child: Container(
            margin: const EdgeInsets.all(16),
            decoration: BoxDecoration(
              border: Border.all(color: Colors.grey.shade400),
            ),
            child: LayoutBuilder(
              builder: (context, constraints) {
                final scale = min(
                  constraints.maxWidth / _realImageWidth,
                  constraints.maxHeight / _realImageHeight,
                );
                final dx = (constraints.maxWidth - _realImageWidth * scale) / 2;
                final dy = (constraints.maxHeight - _realImageHeight * scale) / 2;

                return ClipRect(
                  child: GestureDetector(
                    onPanStart: (d) {
                      if (_box == null) return;
                      final pos = Offset(
                        (d.localPosition.dx - dx) / scale,
                        (d.localPosition.dy - dy) / scale,
                      );
                      final r = 50.0 / scale;

                      final dTL = (pos - _box!.topLeft).distance;
                      final dTR = (pos - _box!.topRight).distance;
                      final dBL = (pos - _box!.bottomLeft).distance;
                      final dBR = (pos - _box!.bottomRight).distance;

                      final minDist = [dTL, dTR, dBL, dBR]
                          .reduce((a, b) => a < b ? a : b);

                      if (minDist < r) {
                        if (minDist == dTL) {
                          _dragType = DragType.topLeft;
                        } else if (minDist == dTR) {
                          _dragType = DragType.topRight;
                        } else if (minDist == dBL) {
                          _dragType = DragType.bottomLeft;
                        } else {
                          _dragType = DragType.bottomRight;
                        }
                      } else if (_box!.contains(pos)) {
                        _dragType = DragType.body;
                      } else {
                        _dragType = DragType.none;
                      }
                    },
                    onPanUpdate: (d) {
                      if (_dragType == DragType.none || _box == null) return;
                      final delta = d.delta / scale;
                      double l = _box!.left,
                          t = _box!.top,
                          r = _box!.right,
                          b = _box!.bottom;
                      if (_dragType == DragType.body) {
                        l += delta.dx;
                        r += delta.dx;
                        t += delta.dy;
                        b += delta.dy;
                      } else {
                        if (_dragType == DragType.topLeft) {
                          l = (l + delta.dx).clamp(0.0, r - 20);
                          t = (t + delta.dy).clamp(0.0, b - 20);
                        }
                        if (_dragType == DragType.topRight) {
                          r = (r + delta.dx).clamp(l + 20, _realImageWidth);
                          t = (t + delta.dy).clamp(0.0, b - 20);
                        }
                        if (_dragType == DragType.bottomLeft) {
                          l = (l + delta.dx).clamp(0.0, r - 20);
                          b = (b + delta.dy).clamp(t + 20, _realImageHeight);
                        }
                        if (_dragType == DragType.bottomRight) {
                          r = (r + delta.dx).clamp(l + 20, _realImageWidth);
                          b = (b + delta.dy).clamp(t + 20, _realImageHeight);
                        }
                      }
                      setState(() => _box = Rect.fromLTRB(l, t, r, b));
                    },
                    onPanEnd: (_) => _dragType = DragType.none,
                    child: Stack(
                      children: [
                        Positioned(
                          left: dx,
                          top: dy,
                          width: _realImageWidth * scale,
                          height: _realImageHeight * scale,
                          child: Image.file(
                            File(widget.imagePath),
                            fit: BoxFit.fill,
                          ),
                        ),
                        if (_box != null)
                          Positioned.fill(
                            child: CustomPaint(
                              painter: _BoundingBoxPainter(
                                box: _box!,
                                scale: scale,
                                dx: dx,
                                dy: dy,
                              ),
                            ),
                          ),
                      ],
                    ),
                  ),
                );
              },
            ),
          ),
        ),
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
          child: Row(
            children: [
              Expanded(
                child: SizedBox(
                  height: 50,
                  child: OutlinedButton(
                    onPressed: () => Navigator.pop(context),
                    style: OutlinedButton.styleFrom(
                      side: const BorderSide(color: Colors.black26),
                    ),
                    child: const Text(
                      'Отмена',
                      style: TextStyle(color: Colors.black),
                    ),
                  ),
                ),
              ),
              const SizedBox(width: 16),
              Expanded(
                child: SizedBox(
                  height: 50,
                  child: ElevatedButton(
                    onPressed: _apply,
                    style: ElevatedButton.styleFrom(
                      backgroundColor: Colors.grey.shade200,
                      elevation: 0,
                      shape: RoundedRectangleBorder(
                        borderRadius: BorderRadius.circular(4),
                        side: const BorderSide(color: Colors.black12),
                      ),
                    ),
                    child: const Text(
                      'Применить',
                      style: TextStyle(color: Colors.black),
                    ),
                  ),
                ),
              ),
            ],
          ),
        ),
      ],
    );
  }
}

class _BoundingBoxPainter extends CustomPainter {
  final Rect box;
  final double scale, dx, dy;

  _BoundingBoxPainter({
    required this.box,
    required this.scale,
    required this.dx,
    required this.dy,
  });

  @override
  void paint(Canvas canvas, Size size) {
    final b = Rect.fromLTRB(
      box.left * scale + dx,
      box.top * scale + dy,
      box.right * scale + dx,
      box.bottom * scale + dy,
    );

    canvas.drawRect(
      b,
      Paint()
        ..color = Colors.blueAccent
        ..strokeWidth = 3
        ..style = PaintingStyle.stroke,
    );

    for (var p in [b.topLeft, b.topRight, b.bottomLeft, b.bottomRight]) {
      canvas.drawCircle(p, 10, Paint()..color = Colors.white);
      canvas.drawCircle(
        p,
        10,
        Paint()
          ..color = Colors.blueAccent
          ..style = PaintingStyle.stroke
          ..strokeWidth = 3,
      );
    }
  }

  @override
  bool shouldRepaint(covariant _BoundingBoxPainter old) =>
      old.box != box || old.scale != scale || old.dx != dx || old.dy != dy;
}