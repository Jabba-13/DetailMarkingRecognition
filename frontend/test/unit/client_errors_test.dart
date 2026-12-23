import 'package:detail_marking_recognition/core/network/api_exception.dart';
import 'package:detail_marking_recognition/core/storage/token_storage.dart';
import 'package:detail_marking_recognition/features/recognition/data/recognition_api.dart';
import 'package:dio/dio.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';

import '../api_client_test.dart'
    show MemoryTokens, failure, makeClient, nextTokens, reply;

ApiException parseError(
  DioExceptionType type, {
  Object? body,
  int status = 503,
}) {
  final request = RequestOptions(path: '/recognitions');
  return ApiException.fromDioException(
    DioException(
      requestOptions: request,
      type: type,
      response: body == null
          ? null
          : Response(
              requestOptions: request,
              statusCode: status,
              data: body,
              headers: Headers.fromMap({
                'retry-after': ['37'],
              }),
            ),
    ),
  );
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  for (final entry in {
    DioExceptionType.connectionTimeout: 'NETWORK_TIMEOUT',
    DioExceptionType.receiveTimeout: 'NETWORK_TIMEOUT',
    DioExceptionType.sendTimeout: 'NETWORK_TIMEOUT',
    DioExceptionType.transformTimeout: 'NETWORK_TIMEOUT',
    DioExceptionType.connectionError: 'NETWORK_ERROR',
    DioExceptionType.unknown: 'NETWORK_ERROR',
    DioExceptionType.cancel: 'CANCELLED',
    DioExceptionType.badCertificate: 'BAD_CERT',
    DioExceptionType.badResponse: 'NETWORK_ERROR',
  }.entries) {
    test('Б44: ${entry.key} без тела ответа', () {
      final error = parseError(entry.key);
      expect(error.code, entry.value);
      expect(error.isSessionError, isFalse);
      expect(error.message, isNotEmpty);
    });
  }

  test('Б45: вложенная ошибка FastAPI сохраняет детали и срок ожидания', () {
    final error = parseError(
      DioExceptionType.badResponse,
      status: 429,
      body: {
        'detail': {
          'error': {
            'code': 'LOGIN_RATE_LIMITED',
            'message': 'Подождите',
            'details': [1, 2],
          },
        },
      },
    );
    expect(error.code, 'LOGIN_RATE_LIMITED');
    expect(error.statusCode, 429);
    expect(error.details, [1, 2]);
    expect(error.retryAfterSeconds, 37);
    expect(error.toString(), contains('Подождите'));
  });

  test('Б46: текстовый ответ прокси сохраняет HTTP-статус', () {
    final error = parseError(DioExceptionType.badResponse, body: 'Unavailable');
    expect(error.code, 'HTTP_503');
    expect(error.statusCode, 503);
    expect(error.message, contains('503'));
  });

  for (final bad in ['{', '[1]', '{"access_token":42}']) {
    test('Б47: повреждённое хранилище $bad очищается', () async {
      FlutterSecureStorage.setMockInitialValues({
        'auth_tokens': bad,
        'access_token': 'old',
        'refresh_token': 'previous',
        'other': 'keep',
      });
      final storage = TokenStorage();
      expect(await storage.readTokens(), isNull);
      expect(await const FlutterSecureStorage().readAll(), {'other': 'keep'});
    });
  }

  test('Б48: чтение старой пары до и после выхода', () async {
    FlutterSecureStorage.setMockInitialValues({
      'access_token': 'old',
      'refresh_token': 'previous',
    });
    final storage = TokenStorage();
    expect(await storage.getAccessToken(), 'old');
    expect(await storage.getRefreshToken(), 'previous');
    await storage.clearAll();
    expect(await storage.readTokens(), isNull);
  });

  test('Б49: второй отказ после обновления завершает сеанс', () async {
    final storage = MemoryTokens();
    var lost = 0;
    final calls = <String>[];
    final client =
        makeClient(storage, (opts, _) {
            calls.add(opts.path);
            if (opts.path.endsWith('/refresh')) return reply(nextTokens);
            return failure(ApiException.invalidAccessToken);
          })
          ..onAuthLost = () {
            lost++;
          };
    await expectLater(
      client.get('/field-classes'),
      throwsA(isA<ApiException>().having((e) => e.statusCode, 'status', 401)),
    );
    expect(calls, ['/field-classes', '/auth/refresh', '/field-classes']);
    expect(storage.tokens, isNull);
    expect(lost, 1);
  });

  test('Б50: без refresh-токена клиент не повторяет запрос', () async {
    final storage = MemoryTokens()..tokens = null;
    var requests = 0;
    final client = makeClient(storage, (opts, _) {
      requests++;
      return failure(ApiException.accessTokenExpired);
    });
    await expectLater(
      client.get('/field-classes'),
      throwsA(
        isA<ApiException>().having(
          (e) => e.code,
          'code',
          ApiException.invalidRefreshToken,
        ),
      ),
    );
    expect(requests, 1);
    expect(storage.clears, 1);
  });

  test('Б51: справочник сохраняет идентификаторы и порядок классов', () async {
    final client = makeClient(MemoryTokens(), (opts, _) {
      expect(opts.path, '/field-classes');
      expect(opts.method, 'GET');
      return reply({
        'items': [
          {'id': 47, 'name': 'Неизвестно'},
          {'id': 11, 'name': 'Артикул'},
        ],
        'unknown_class_id': 47,
      });
    });
    final result = await RecognitionApi(client: client).fetchFieldClasses();
    expect(result.unknownClassId, 47);
    expect(result.items.map((c) => c.id), [47, 11]);
    expect(result.items.map((c) => c.name), ['Неизвестно', 'Артикул']);
  });
}
