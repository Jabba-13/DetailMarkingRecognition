import 'package:dio/dio.dart';

/// Единый тип исключения приложения.
/// Разбирает:
/// - сетевые ошибки Dio (таймауты, отсутствие связи и т.п.);
/// - структурированные ошибки бэкенда вида
///   `{"error": {"code": ..., "message": ..., "details": [...]}}`,
///   а также `{"detail": {"error": {...}}}` — дефолт FastAPI HTTPException.
class ApiException implements Exception {
  final String code;
  final String message;
  final int? statusCode;
  final List<dynamic>? details;
  final int? retryAfterSeconds;

  ApiException({
    required this.code,
    required this.message,
    this.statusCode,
    this.details,
    this.retryAfterSeconds,
  });

  factory ApiException.fromDioException(DioException e) {
    final t = e.type;
    if (t == DioExceptionType.connectionTimeout ||
        t == DioExceptionType.sendTimeout ||
        t == DioExceptionType.receiveTimeout ||
        t == DioExceptionType.transformTimeout) {
      return ApiException(
        code: 'NETWORK_TIMEOUT',
        message: 'Превышено время ожидания ответа сервера',
      );
    }
    if (t == DioExceptionType.connectionError ||
        t == DioExceptionType.unknown) {
      return ApiException(
        code: 'NETWORK_ERROR',
        message: 'Нет связи с сервером',
      );
    }
    if (t == DioExceptionType.cancel) {
      return ApiException(code: 'CANCELLED', message: 'Запрос отменён');
    }
    if (t == DioExceptionType.badCertificate) {
      return ApiException(code: 'BAD_CERT', message: 'Ошибка сертификата');
    }

    // t == DioExceptionType.badResponse — разбираем тело ответа
    final response = e.response;
    if (response == null) {
      return ApiException(
        code: 'NETWORK_ERROR',
        message: 'Нет ответа от сервера',
      );
    }

    final data = response.data;
    if (data is Map) {
      // Поддерживаем оба формата:
      //   {"error": {...}}                 — как в документе проектирования
      //   {"detail": {"error": {...}}}     — дефолт FastAPI HTTPException
      final err =
          data['error'] ??
          (data['detail'] is Map ? (data['detail'] as Map)['error'] : null);
      if (err is Map) {
        return ApiException(
          code: err['code']?.toString() ?? 'UNKNOWN',
          message: err['message']?.toString() ?? 'Ошибка',
          statusCode: response.statusCode,
          details: err['details'] is List ? err['details'] as List : null,
          retryAfterSeconds: int.tryParse(
            response.headers.value('retry-after') ?? '',
          ),
        );
      }
    }

    return ApiException(
      code: 'HTTP_${response.statusCode}',
      message: 'Ошибка сервера (${response.statusCode})',
      statusCode: response.statusCode,
    );
  }

  @override
  String toString() => 'ApiException($code): $message';

  bool get isSessionError => statusCode == 401 && code != invalidCredentials;

  // === Коды ошибок бэкенда (см. раздел «Ошибки» в документе проектирования) ===

  static const invalidRequest = 'INVALID_REQUEST';
  static const invalidCredentials = 'INVALID_CREDENTIALS';
  static const accessTokenExpired = 'ACCESS_TOKEN_EXPIRED';
  static const invalidAccessToken = 'INVALID_ACCESS_TOKEN';
  static const invalidRefreshToken = 'INVALID_REFRESH_TOKEN';
  static const loginRateLimited = 'LOGIN_RATE_LIMITED';
  static const recognitionNotFound = 'RECOGNITION_NOT_FOUND';
  static const resultAlreadyConfirmed = 'RESULT_ALREADY_CONFIRMED';
  static const imageTooLarge = 'IMAGE_TOO_LARGE';
  static const unsupportedImage = 'UNSUPPORTED_IMAGE';
  static const noFieldsDetected = 'NO_FIELDS_DETECTED';
  static const validationError = 'VALIDATION_ERROR';
  static const adUnavailable = 'AD_UNAVAILABLE';
  static const dbUnavailable = 'DB_UNAVAILABLE';
  static const storageUnavailable = 'STORAGE_UNAVAILABLE';
  static const ocrUnavailable = 'OCR_UNAVAILABLE';
  static const saveFailed = 'SAVE_FAILED';
  static const recognitionTimeout = 'RECOGNITION_TIMEOUT';

  // === Клиентские коды (не от бэкенда) ===

  static const networkError = 'NETWORK_ERROR';
  static const networkTimeout = 'NETWORK_TIMEOUT';
  static const cancelled = 'CANCELLED';
  static const badCert = 'BAD_CERT';
}
