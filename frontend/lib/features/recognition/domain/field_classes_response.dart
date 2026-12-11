
import 'field_class.dart';

/// Ответ GET /field-classes: справочник классов + идентификатор «Неизвестный».
class FieldClassesResponse {
  final List<FieldClass> items;
  final int unknownClassId;

  FieldClassesResponse({
    required this.items,
    required this.unknownClassId,
  });

  factory FieldClassesResponse.fromJson(Map<String, dynamic> json) {
    return FieldClassesResponse(
      items: (json['items'] as List)
          .map((e) => FieldClass.fromJson(e as Map<String, dynamic>))
          .toList(),
      unknownClassId: json['unknown_class_id'] as int,
    );
  }
}