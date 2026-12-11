import 'dart:math';

class DetectedField {
  final int fieldClassId;
  final String? suggestedText;
  final List<List<double>> polygon;

  DetectedField({
    required this.fieldClassId,
    this.suggestedText,
    required List<List<double>> polygon,
  }) : polygon = List.unmodifiable(
         polygon.map((point) => List<double>.unmodifiable(point)),
       );

  factory DetectedField.fromJson(Map<String, dynamic> json) => DetectedField(
    fieldClassId: json['field_class_id'] as int,
    suggestedText: json['suggested_text'] as String?,
    polygon: (json['polygon'] as List)
        .map(
          (point) => (point as List)
              .map((value) => (value as num).toDouble())
              .toList(),
        )
        .toList(),
  );
}

class RecognitionResult {
  final String recognitionId;
  final DateTime expiresAt;
  final int imageWidth;
  final int imageHeight;
  final List<DetectedField> detectedFields;

  RecognitionResult({
    required this.recognitionId,
    required this.expiresAt,
    required this.imageWidth,
    required this.imageHeight,
    required List<DetectedField> detectedFields,
  }) : detectedFields = List.unmodifiable(detectedFields);

  factory RecognitionResult.fromJson(Map<String, dynamic> json) =>
      RecognitionResult(
        recognitionId: json['recognition_id'] as String,
        expiresAt: DateTime.parse(json['expires_at'] as String),
        imageWidth: json['image']['width'] as int,
        imageHeight: json['image']['height'] as int,
        detectedFields: (json['detected_fields'] as List)
            .map(
              (field) => DetectedField.fromJson(field as Map<String, dynamic>),
            )
            .toList(),
      );
}

// Те же ограничения, что у verified_fields в API.
bool isValidPolygon(List<List<double>> points, double width, double height) {
  if (points.length < 3 || points.length > 256) return false;
  final seen = <String>{};
  for (final point in points) {
    if (point.length != 2 || point.any((value) => !value.isFinite))
      return false;
    final x = point[0], y = point[1];
    if (x < 0 ||
        y < 0 ||
        x > width ||
        y > height ||
        !seen.add('${x == 0 ? 0.0 : x},${y == 0 ? 0.0 : y}')) {
      return false;
    }
  }
  double cross(List<double> a, List<double> b, List<double> c) =>
      (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
  bool onSegment(List<double> a, List<double> b, List<double> p) =>
      cross(a, b, p) == 0 &&
      p[0] >= min(a[0], b[0]) &&
      p[0] <= max(a[0], b[0]) &&
      p[1] >= min(a[1], b[1]) &&
      p[1] <= max(a[1], b[1]);

  var area = 0.0;
  for (var i = 0; i < points.length; i++) {
    final a = points[i], b = points[(i + 1) % points.length];
    area += a[0] * b[1] - b[0] * a[1];
    for (var j = i + 2; j < points.length; j++) {
      if (i == 0 && j == points.length - 1) continue;
      final c = points[j], d = points[(j + 1) % points.length];
      final abc = cross(a, b, c), abd = cross(a, b, d);
      final cda = cross(c, d, a), cdb = cross(c, d, b);
      if ((abc < 0 && abd > 0 || abc > 0 && abd < 0) &&
              (cda < 0 && cdb > 0 || cda > 0 && cdb < 0) ||
          onSegment(a, b, c) ||
          onSegment(a, b, d) ||
          onSegment(c, d, a) ||
          onSegment(c, d, b)) {
        return false;
      }
    }
  }
  return area.isFinite && area != 0;
}
