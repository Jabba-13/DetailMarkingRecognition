// Идентификатор и название класса поля.
class FieldClass {
  final int id;
  final String name;

  FieldClass({required this.id, required this.name});

  factory FieldClass.fromJson(Map<String, dynamic> json) {
    return FieldClass(
      id: json['id'],
      name: json['name'],
    );
  }
}