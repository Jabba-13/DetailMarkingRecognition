import 'dart:io';

import 'package:dio/dio.dart';

import '../../../core/network/api_client.dart';
import '../domain/field_classes_response.dart';
import '../domain/recognition_history_item.dart';
import '../domain/recognition_result.dart';

class RecognitionApi {
  RecognitionApi({ApiClient? client}) : _api = client ?? ApiClient();
  final ApiClient _api;

  Future<RecognitionResult> recognize(File photo) async {
    // Отправляем тот же файл, который пользователь видит в предпросмотре.
    // При refresh создаём новый multipart, сохраняя исходные байты.
    final response = await _api.postMultipart<Map<String, dynamic>>(
      '/recognitions',
      () async => FormData.fromMap({
        'photo': await MultipartFile.fromFile(
          photo.path,
          filename: photo.uri.pathSegments.last,
        ),
      }),
    );
    return RecognitionResult.fromJson(response.data!);
  }

  Future<FieldClassesResponse> fetchFieldClasses() async {
    final response = await _api.get<Map<String, dynamic>>('/field-classes');
    return FieldClassesResponse.fromJson(response.data!);
  }

  Future<List<RecognitionHistoryItem>> fetchHistory() async {
    final response = await _api.get<Map<String, dynamic>>(
      '/recognitions/history',
    );
    return (response.data!['items'] as List)
        .map(
          (item) =>
              RecognitionHistoryItem.fromJson(item as Map<String, dynamic>),
        )
        .toList(growable: false);
  }

  Future<void> confirmResult(
    String recognitionId,
    List<Map<String, dynamic>> verifiedFields,
  ) async {
    await _api.post<Map<String, dynamic>>(
      '/recognitions/$recognitionId/confirm',
      data: {'confirmed': true, 'verified_fields': verifiedFields},
    );
  }
}
