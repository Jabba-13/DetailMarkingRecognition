import 'dart:io';
import 'dart:math';

import 'package:flutter/gestures.dart';

import 'package:material_ui/material_ui.dart';

import '../domain/recognition_result.dart';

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
  late List<Offset> _points;
  int? _selected;
  int? _dragged;
  bool _moving = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _reset();
  }

  void _reset() {
    _points = widget.initialPolygon.isEmpty
        ? [
            Offset(widget.imageWidth * .1, widget.imageHeight * .1),
            Offset(widget.imageWidth * .5, widget.imageHeight * .1),
            Offset(widget.imageWidth * .5, widget.imageHeight * .3),
            Offset(widget.imageWidth * .1, widget.imageHeight * .3),
          ]
        : widget.initialPolygon.map((p) => Offset(p[0], p[1])).toList();
    _selected = null;
    _error = null;
  }

  bool _contains(Offset point) {
    final path = Path()..addPolygon(_points, true);
    return path.contains(point);
  }

  void _apply() {
    final polygon = _points.map((p) => [p.dx, p.dy]).toList();
    if (!isValidPolygon(polygon, widget.imageWidth, widget.imageHeight)) {
      setState(
        () => _error =
            'Область должна иметь ненулевую площадь и не пересекать сама себя.',
      );
      return;
    }
    Navigator.pop(context, polygon);
  }

  void _addVertex() {
    if (_points.length >= 256) return;
    final index = _selected ?? 0;
    setState(() {
      final next = _points[(index + 1) % _points.length];
      _points.insert(index + 1, (_points[index] + next) / 2);
      _selected = index + 1;
      _error = null;
    });
  }

  @override
  Widget build(BuildContext context) => Dialog(
    insetPadding: const EdgeInsets.all(16),
    child: SizedBox(
      height: MediaQuery.sizeOf(context).height * .85,
      child: Column(
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 8, 8, 0),
            child: Row(
              children: [
                Expanded(
                  child: Text(
                    widget.fieldIndex < 0
                        ? 'Область нового поля'
                        : 'Область поля ${widget.fieldIndex + 1}',
                    style: Theme.of(context).textTheme.titleMedium,
                  ),
                ),
                TextButton(
                  onPressed: () => setState(_reset),
                  child: const Text('Сбросить'),
                ),
                IconButton(
                  onPressed: () => Navigator.pop(context),
                  icon: const Icon(Icons.close),
                ),
              ],
            ),
          ),
          const Padding(
            padding: EdgeInsets.symmetric(horizontal: 16),
            child: Text(
              'Перемещайте вершины или всю область. '
              'Нажмите на вершину, чтобы выбрать её.',
            ),
          ),
          Expanded(
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: LayoutBuilder(
                builder: (context, constraints) {
                  final scale = min(
                    constraints.maxWidth / widget.imageWidth,
                    constraints.maxHeight / widget.imageHeight,
                  );
                  final origin = Offset(
                    (constraints.maxWidth - widget.imageWidth * scale) / 2,
                    (constraints.maxHeight - widget.imageHeight * scale) / 2,
                  );
                  Offset toImage(Offset position) =>
                      (position - origin) / scale;
                  int? nearest(Offset position) {
                    var distance = 24 / scale;
                    int? index;
                    for (var i = 0; i < _points.length; i++) {
                      final current = (_points[i] - position).distance;
                      if (current < distance) {
                        index = i;
                        distance = current;
                      }
                    }
                    return index;
                  }

                  return ClipRect(
                    child: GestureDetector(
                      key: const ValueKey('polygon-editor'),
                      dragStartBehavior: DragStartBehavior.down,
                      behavior: HitTestBehavior.opaque,
                      onTapDown: (event) => setState(() {
                        _selected = nearest(toImage(event.localPosition));
                      }),
                      onPanStart: (event) {
                        final point = toImage(event.localPosition);
                        _dragged = nearest(point);
                        _moving = _dragged == null && _contains(point);
                        if (_dragged != null) {
                          setState(() => _selected = _dragged);
                        }
                      },
                      onPanUpdate: (event) {
                        final delta = event.delta / scale;
                        if (_dragged != null) {
                          final point = _points[_dragged!] + delta;
                          setState(() {
                            _points[_dragged!] = Offset(
                              point.dx.clamp(0, widget.imageWidth).toDouble(),
                              point.dy.clamp(0, widget.imageHeight).toDouble(),
                            );
                            _error = null;
                          });
                        } else if (_moving) {
                          final left = _points.map((p) => p.dx).reduce(min);
                          final right = _points.map((p) => p.dx).reduce(max);
                          final top = _points.map((p) => p.dy).reduce(min);
                          final bottom = _points.map((p) => p.dy).reduce(max);
                          final movement = Offset(
                            delta.dx
                                .clamp(-left, widget.imageWidth - right)
                                .toDouble(),
                            delta.dy
                                .clamp(-top, widget.imageHeight - bottom)
                                .toDouble(),
                          );
                          setState(() {
                            _points = _points.map((p) => p + movement).toList();
                            _error = null;
                          });
                        }
                      },
                      onPanEnd: (_) {
                        _dragged = null;
                        _moving = false;
                      },
                      child: Stack(
                        children: [
                          Positioned(
                            left: origin.dx,
                            top: origin.dy,
                            width: widget.imageWidth * scale,
                            height: widget.imageHeight * scale,
                            child: Image.file(
                              File(widget.imagePath),
                              fit: BoxFit.fill,
                            ),
                          ),
                          Positioned.fill(
                            child: CustomPaint(
                              painter: _PolygonPainter(
                                points: List.of(_points),
                                scale: scale,
                                origin: origin,
                                selected: _selected,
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
          Wrap(
            alignment: WrapAlignment.center,
            children: [
              TextButton(
                onPressed: _points.length < 256 ? _addVertex : null,
                child: const Text('Добавить вершину'),
              ),
              TextButton(
                onPressed: _selected != null && _points.length > 3
                    ? () => setState(() {
                        _points.removeAt(_selected!);
                        _selected = null;
                        _error = null;
                      })
                    : null,
                child: const Text('Удалить вершину'),
              ),
            ],
          ),
          if (_error != null)
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 16),
              child: Text(
                _error!,
                style: TextStyle(color: Theme.of(context).colorScheme.error),
              ),
            ),
          Padding(
            padding: const EdgeInsets.all(16),
            child: Row(
              children: [
                Expanded(
                  child: OutlinedButton(
                    onPressed: () => Navigator.pop(context),
                    child: const Text('Отмена'),
                  ),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: ElevatedButton(
                    onPressed: _apply,
                    child: const Text('Применить'),
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    ),
  );
}

class _PolygonPainter extends CustomPainter {
  final List<Offset> points;
  final double scale;
  final Offset origin;
  final int? selected;

  _PolygonPainter({
    required this.points,
    required this.scale,
    required this.origin,
    required this.selected,
  });

  @override
  void paint(Canvas canvas, Size size) {
    final vertices = points.map((p) => p * scale + origin).toList();
    final path = Path()..addPolygon(vertices, true);
    canvas.drawPath(path, Paint()..color = const Color(0x22003274));
    canvas.drawPath(
      path,
      Paint()
        ..color = Colors.blueAccent
        ..strokeWidth = 2
        ..style = PaintingStyle.stroke,
    );
    for (var i = 0; i < vertices.length; i++) {
      canvas.drawCircle(
        vertices[i],
        i == selected ? 9 : 7,
        Paint()..color = i == selected ? Colors.orange : Colors.white,
      );
      canvas.drawCircle(
        vertices[i],
        i == selected ? 9 : 7,
        Paint()
          ..color = Colors.blueAccent
          ..style = PaintingStyle.stroke
          ..strokeWidth = 2,
      );
    }
  }

  @override
  bool shouldRepaint(covariant _PolygonPainter old) => true;
}
