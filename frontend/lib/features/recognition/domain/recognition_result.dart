// Исходный и подтверждаемый результаты распознавания.
class DetectedField {
  final int fieldClassId;
  final String? suggestedText; 
  final List<List<double>> polygon;

  DetectedField({
    required this.fieldClassId,
    this.suggestedText,
    required this.polygon,
  });

  factory DetectedField.fromJson(Map<String, dynamic> json) {
    return DetectedField(
      fieldClassId: json['field_class_id'],
      suggestedText: json['suggested_text'],
      polygon: (json['polygon'] as List).map((point) {
        return (point as List).map<double>((e) => (e as num).toDouble()).toList();
      }).toList(),
    );
  }
}

class RecognitionResult {
  final String recognitionId;
  final int imageWidth;
  final int imageHeight;
  final List<DetectedField> detectedFields;

  RecognitionResult({
    required this.recognitionId,
    required this.imageWidth,
    required this.imageHeight,
    required this.detectedFields,
  });

  factory RecognitionResult.fromJson(Map<String, dynamic> json) {
    return RecognitionResult(
      recognitionId: json['recognition_id'],
      imageWidth: json['image']['width'],
      imageHeight: json['image']['height'],
      detectedFields: (json['detected_fields'] as List)
          .map((field) => DetectedField.fromJson(field))
          .toList(),
    );
  }
}