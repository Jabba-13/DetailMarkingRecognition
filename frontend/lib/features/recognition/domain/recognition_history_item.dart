class RecognitionHistoryItem {
  const RecognitionHistoryItem({
    required this.number,
    required this.createdAt,
    required this.text,
  });

  final int number;
  final DateTime createdAt;
  final String? text;

  factory RecognitionHistoryItem.fromJson(Map<String, dynamic> json) =>
      RecognitionHistoryItem(
        number: json['number'] as int,
        createdAt: DateTime.parse(json['created_at'] as String),
        text: json['text'] as String?,
      );
}
