import 'dart:io';
import 'package:dio/dio.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter_image_compress/flutter_image_compress.dart';
import '../../../core/network/api_client.dart';
import '../../../core/network/api_exception.dart';
import '../../../core/storage/token_storage.dart';
import '../domain/recognition_result.dart';
import '../domain/field_class.dart';
import '../domain/field_classes_response.dart';

class RecognitionApi {
  final ApiClient _apiClient = ApiClient();
  final TokenStorage _storage = TokenStorage();

  /// Mock активен только в debug-сборке и только при токене с префиксом `mock_`.
  /// В release-сборке возвращает false всегда — защита от случайного
  /// срабатывания, если в хранилище остался mock-токен.
  Future<bool> _isMock() async {
    if (!kDebugMode) return false;
    return _storage.isMockMode();
  }

  Future<File> _compressImage(File file) async {
    try {
      if (kDebugMode) {
        final original = await file.length();
        debugPrint('🟡 [СЖАТИЕ] Оригинал: '
            '${(original / 1024 / 1024).toStringAsFixed(2)} МБ');
      }
      final targetPath =
          '${file.parent.path}/compressed_${file.uri.pathSegments.last}';
      final compressed = await FlutterImageCompress.compressAndGetFile(
        file.absolute.path,
        targetPath,
        quality: 85,
        minWidth: 1920,
        minHeight: 1080,
        format: CompressFormat.jpeg,
      );
      if (compressed != null) {
        if (kDebugMode) {
          final s = await File(compressed.path).length();
          debugPrint('🟢 [СЖАТИЕ] Сжато: '
              '${(s / 1024 / 1024).toStringAsFixed(2)} МБ');
        }
        return File(compressed.path);
      }
    } catch (e) {
      debugPrint('🔴 [СЖАТИЕ] Ошибка: $e');
    }
    return file;
  }

  Future<RecognitionResult> recognize(File photo) async {
    // ---- MOCK ----
    if (await _isMock()) {
      await Future.delayed(const Duration(milliseconds: 800));
      return _mockResult();
    }

    // ---- PRODUCTION ----
    final compressed = await _compressImage(photo);
    try {
      for (int attempt = 0; attempt < 2; attempt++) {
        final form = FormData.fromMap({
          'photo': await MultipartFile.fromFile(
            compressed.path,
            filename: compressed.uri.pathSegments.last,
          ),
        });
        try {
          final resp = await _apiClient.postMultipart('/recognitions', form);
          return RecognitionResult.fromJson(resp.data as Map<String, dynamic>);
        } on DioException catch (e) {
          final code = _extractCode(e);
          if (attempt == 0 &&
              (code == ApiException.accessTokenExpired ||
                  code == ApiException.invalidAccessToken)) {
            final ok = await _apiClient.tryRefresh();
            if (ok) continue;
          }
          throw ApiException.fromDioException(e);
        }
      }
      throw ApiException(
        code: 'RETRY_FAILED',
        message: 'Не удалось выполнить запрос после обновления доступа',
      );
    } finally {
      if (compressed.path != photo.path) {
        try {
          await compressed.delete();
        } catch (_) {}
      }
    }
  }

  Future<FieldClassesResponse> fetchFieldClasses() async {
    // ---- MOCK ----
    if (await _isMock()) {
      await Future.delayed(const Duration(milliseconds: 300));
      return FieldClassesResponse(
        items: [
          FieldClass(id: 1, name: 'Артикул'),
          FieldClass(id: 2, name: 'Порядковый номер'),
          FieldClass(id: 3, name: 'Неизвестный'),
        ],
        unknownClassId: 3,
      );
    }

    // ---- PRODUCTION ----
    try {
      final resp = await _apiClient.get('/field-classes');
      return FieldClassesResponse.fromJson(resp.data as Map<String, dynamic>);
    } on DioException catch (e) {
      throw ApiException.fromDioException(e);
    }
  }

  Future<bool> confirmResult(
    String recognitionId,
    List<Map<String, dynamic>> verifiedFields,
  ) async {
    // ---- MOCK ----
    if (await _isMock()) {
      await Future.delayed(const Duration(milliseconds: 500));
      if (kDebugMode) {
        debugPrint('🟡 [MOCK] confirmResult: '
            'recognitionId=$recognitionId, '
            'fields=${verifiedFields.length}');
      }
      return true;
    }

    // ---- PRODUCTION ----
    try {
      await _apiClient.post('/recognitions/$recognitionId/confirm', data: {
        'confirmed': true,
        'verified_fields': verifiedFields,
      });
      return true;
    } on DioException catch (e) {
      throw ApiException.fromDioException(e);
    }
  }

  String? _extractCode(DioException e) {
    final data = e.response?.data;
    if (data is Map && data['error'] is Map) {
      return (data['error'] as Map)['code']?.toString();
    }
    return null;
  }

  RecognitionResult _mockResult() {
    List<List<double>> box(double l, double t, double r, double b) => [
          [l, t],
          [r, t],
          [r, b],
          [l, b],
        ];
    return RecognitionResult(
      recognitionId: 'mock-${DateTime.now().millisecondsSinceEpoch}',
      imageWidth: 1920,
      imageHeight: 1080,
      detectedFields: [
        DetectedField(
          fieldClassId: 1,
          suggestedText: 'КМ.204-015',
          polygon: box(120, 80, 960, 160),
        ),
        DetectedField(
          fieldClassId: 2,
          suggestedText: '004218',
          polygon: box(120, 180, 700, 260),
        ),
      ],
    );
  }
}