import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:detail_marking_recognition/core/network/api_client.dart';
import 'package:detail_marking_recognition/core/network/api_exception.dart';
import 'package:detail_marking_recognition/core/storage/token_storage.dart';
import 'package:detail_marking_recognition/features/auth/data/auth_api.dart';
import 'package:detail_marking_recognition/features/auth/domain/auth_tokens.dart';
import 'package:detail_marking_recognition/features/recognition/data/recognition_api.dart';

class MemoryTokens extends TokenStorage {
  AuthTokens? tokens = const AuthTokens(
    accessToken: 'expired-access',
    refreshToken: 'opaque-refresh',
  );
  int clears = 0;

  @override
  Future<String?> readServer() async => 'http://api.test/api';

  @override
  Future<String> getDeviceId() async => 'a' * 64;

  @override
  Future<AuthTokens?> readTokens() async => tokens;
  @override
  Future<void> saveTokens(String access, String refresh) async {
    tokens = AuthTokens(accessToken: access, refreshToken: refresh);
  }

  @override
  Future<void> clearAll() async {
    tokens = null;
    clears++;
  }
}

class ApiAdapter implements HttpClientAdapter {
  final FutureOr<ResponseBody> Function(RequestOptions, List<int>) respond;
  ApiAdapter(this.respond);

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async {
    final bytes = <int>[];
    if (requestStream != null) {
      await for (final chunk in requestStream) {
        bytes.addAll(chunk);
      }
    }
    return respond(options, bytes);
  }

  @override
  void close({bool force = false}) {}
}

ResponseBody reply(Object data, [int status = 200]) => ResponseBody.fromString(
  jsonEncode(data),
  status,
  headers: {
    Headers.contentTypeHeader: [Headers.jsonContentType],
  },
);

ResponseBody failure(String code, [int status = 401]) => reply({
  'error': {'code': code, 'message': code, 'details': []},
}, status);

const nextTokens = {
  'access_token': 'new-access',
  'refresh_token': 'rotated-opaque-refresh',
};

ApiClient makeClient(
  MemoryTokens storage,
  FutureOr<ResponseBody> Function(RequestOptions, List<int>) respond,
) => ApiClient(
  storage: storage,
  dio: Dio(BaseOptions(baseUrl: 'http://api.test/api'))
    ..httpClientAdapter = ApiAdapter(respond),
);

final apiError = isA<ApiException>();

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  test('base URL includes the API prefix exactly once', () {
    expect(
      ApiClient.apiBaseUrl('http://server:8000'),
      'http://server:8000/api',
    );
    expect(
      ApiClient.apiBaseUrl('http://server:8000/api/'),
      'http://server:8000/api',
    );
    expect(
      () => ApiClient.apiBaseUrl('http://user:pass@server'),
      throwsArgumentError,
    );
  });

  test(
    'login sends JSON without an old bearer and stores both tokens',
    () async {
      final storage = MemoryTokens();
      final client = makeClient(storage, (request, body) {
        expect(request.uri.path, '/api/auth/login');
        expect(request.headers['Authorization'], isNull);
        expect(jsonDecode(utf8.decode(body)), {
          'username': 'employee',
          'password': 'secret',
          'device_id': 'a' * 64,
        });
        return reply(nextTokens);
      });
      final tokens = await AuthApi(client: client).login('employee', 'secret');
      expect(tokens.accessToken, 'new-access');
      expect(storage.tokens!.refreshToken, 'rotated-opaque-refresh');
    },
  );

  test(
    'parallel expired requests share one refresh and replay with new bearer',
    () async {
      final storage = MemoryTokens();
      var refreshes = 0, successes = 0;
      final client = makeClient(storage, (request, _) async {
        if (request.uri.path == '/api/auth/refresh') {
          refreshes++;
          expect(request.data, {'refresh_token': 'opaque-refresh'});
          expect(request.headers['Authorization'], isNull);
          await Future<void>.delayed(const Duration(milliseconds: 20));
          return reply(nextTokens);
        }
        if (request.headers['Authorization'] == 'Bearer expired-access') {
          return failure('ACCESS_TOKEN_EXPIRED');
        }
        expect(request.headers['Authorization'], 'Bearer new-access');
        successes++;
        return reply({'items': [], 'unknown_class_id': 47});
      });
      await Future.wait(List.generate(3, (_) => client.get('/field-classes')));
      expect(refreshes, 1);
      expect(successes, 3);
      expect(storage.tokens!.refreshToken, 'rotated-opaque-refresh');
    },
  );

  test(
    'a late 401 uses the already rotated access without another refresh',
    () async {
      final storage = MemoryTokens();
      final lateResponse = Completer<void>();
      var refreshes = 0;
      final client = makeClient(storage, (request, _) async {
        if (request.uri.path.endsWith('/refresh')) {
          refreshes++;
          return reply(nextTokens);
        }
        if (request.headers['Authorization'] == 'Bearer expired-access') {
          if (request.uri.path.endsWith('/late')) await lateResponse.future;
          return failure('ACCESS_TOKEN_EXPIRED');
        }
        return reply({'ok': true});
      });
      final late = client.get('/late');
      await client.get('/field-classes');
      lateResponse.complete();
      await late;
      expect(refreshes, 1);
    },
  );

  test(
    'photo upload rebuilds multipart after refresh and keeps original bytes',
    () async {
      final directory = Directory.systemTemp.createTempSync('dmr-photo-');
      addTearDown(() => directory.deleteSync(recursive: true));
      final photo = File('${directory.path}/photo.jpg')
        ..writeAsBytesSync([255, 216, 0, 10, 42, 255, 217]);
      final uploads = <List<int>>[];
      final storage = MemoryTokens();
      final client = makeClient(storage, (request, bytes) {
        if (request.uri.path.endsWith('/refresh')) return reply(nextTokens);
        expect(request.uri.path, '/api/recognitions');
        expect(request.contentType, startsWith('multipart/form-data'));
        expect(latin1.decode(bytes), contains('name="photo"'));
        uploads.add(bytes);
        if (uploads.length == 1) return failure('ACCESS_TOKEN_EXPIRED');
        return reply({
          'recognition_id': 'a2bf777f-b359-4606-acf7-e6977890e707',
          'expires_at': '2026-12-11T12:15:00Z',
          'image': {'width': 1920, 'height': 1080},
          'detected_fields': [
            {
              'field_class_id': 29,
              'suggested_text': '004218',
              'polygon': [
                [10, 10],
                [50, 20],
                [45, 40],
                [5, 30],
              ],
            },
          ],
        });
      });
      final result = await RecognitionApi(client: client).recognize(photo);
      expect(uploads, hasLength(2));
      for (final upload in uploads) {
        expect(
          latin1.decode(upload),
          contains(latin1.decode(photo.readAsBytesSync())),
        );
      }
      expect(result.detectedFields.single.suggestedText, '004218');
      expect(result.detectedFields.single.fieldClassId, 29);
    },
  );

  for (final status in [200, 201]) {
    test(
      'confirmation accepts $status with UUID and exact verified text',
      () async {
        final client = makeClient(MemoryTokens(), (request, _) {
          expect(
            request.uri.path,
            '/api/recognitions/a2bf777f-b359-4606-acf7-e6977890e707/confirm',
          );
          expect(request.data, {
            'confirmed': true,
            'verified_fields': [
              {
                'field_class_id': 47,
                'confirmed_text': ' 004218 ',
                'polygon': [
                  [1.0, 1.0],
                  [5.0, 2.0],
                  [4.0, 4.0],
                ],
              },
            ],
          });
          return reply({
            'status': 'saved',
            'photo_id': 'a2bf777f-b359-4606-acf7-e6977890e707',
          }, status);
        });
        await RecognitionApi(client: client)
            .confirmResult('a2bf777f-b359-4606-acf7-e6977890e707', [
              {
                'field_class_id': 47,
                'confirmed_text': ' 004218 ',
                'polygon': [
                  [1.0, 1.0],
                  [5.0, 2.0],
                  [4.0, 4.0],
                ],
              },
            ]);
      },
    );
  }

  test('temporary refresh failure preserves the session for retry', () async {
    final storage = MemoryTokens();
    var authLost = 0;
    final client = makeClient(
      storage,
      (request, _) => request.uri.path.endsWith('/refresh')
          ? failure('DB_UNAVAILABLE', 503)
          : failure('ACCESS_TOKEN_EXPIRED'),
    );
    client.onAuthLost = () => authLost++;
    await expectLater(
      client.get('/field-classes'),
      throwsA(apiError.having((e) => e.code, 'code', 'DB_UNAVAILABLE')),
    );
    expect(storage.tokens!.refreshToken, 'opaque-refresh');
    expect(storage.clears, 0);
    expect(authLost, 0);
  });

  test(
    'login rate limit comes from the API and never triggers refresh',
    () async {
      final storage = MemoryTokens();
      var requests = 0;
      final client = makeClient(storage, (request, _) {
        requests++;
        expect(request.uri.path, '/api/auth/login');
        return ResponseBody.fromString(
          jsonEncode({
            'error': {
              'code': 'LOGIN_RATE_LIMITED',
              'message': 'Повторите позже',
              'details': [],
            },
          }),
          429,
          headers: {
            Headers.contentTypeHeader: [Headers.jsonContentType],
            'retry-after': ['600'],
          },
        );
      });
      await expectLater(
        AuthApi(client: client).login('employee', 'secret'),
        throwsA(
          apiError
              .having((error) => error.code, 'code', 'LOGIN_RATE_LIMITED')
              .having((error) => error.retryAfterSeconds, 'retry after', 600),
        ),
      );
      expect(requests, 1);
      expect(storage.clears, 0);
    },
  );

  test('invalid refresh clears storage and announces auth loss once', () async {
    final storage = MemoryTokens();
    var authLost = 0;
    final client = makeClient(storage, (request, _) async {
      if (request.uri.path.endsWith('/refresh')) {
        await Future<void>.delayed(const Duration(milliseconds: 20));
        return failure('INVALID_REFRESH_TOKEN');
      }
      return failure('ACCESS_TOKEN_EXPIRED');
    });
    client.onAuthLost = () => authLost++;
    await Future.wait(
      List.generate(
        2,
        (_) => expectLater(client.get('/field-classes'), throwsA(apiError)),
      ),
    );
    expect(storage.tokens, isNull);
    expect(storage.clears, 1);
    expect(authLost, 1);
  });

  test(
    'error after replay is the current API error, not the original 401',
    () async {
      final client = makeClient(MemoryTokens(), (request, _) {
        if (request.uri.path.endsWith('/refresh')) return reply(nextTokens);
        return request.headers['Authorization'] == 'Bearer expired-access'
            ? failure('ACCESS_TOKEN_EXPIRED')
            : failure('VALIDATION_ERROR', 422);
      });
      await expectLater(
        client.post('/recognitions/id/confirm', data: {}),
        throwsA(apiError.having((e) => e.code, 'code', 'VALIDATION_ERROR')),
      );
    },
  );

  test('logout cannot be undone by an in-flight refresh response', () async {
    final storage = MemoryTokens();
    final started = Completer<void>(), finish = Completer<void>();
    final client = makeClient(storage, (request, _) async {
      if (request.uri.path.endsWith('/refresh')) {
        started.complete();
        await finish.future;
        return reply(nextTokens);
      }
      if (request.uri.path.endsWith('/logout')) {
        expect(request.data, {'refresh_token': 'opaque-refresh'});
        return reply({'message': 'Сеанс завершён'});
      }
      return failure('ACCESS_TOKEN_EXPIRED');
    });
    final request = expectLater(
      client.get('/field-classes'),
      throwsA(apiError.having((e) => e.code, 'code', 'SESSION_CHANGED')),
    );
    await started.future;
    await client.logout();
    finish.complete();
    await request;
    expect(storage.tokens, isNull);
  });

  test(
    'failed logout clears local tokens while reporting server failure',
    () async {
      final storage = MemoryTokens();
      final client = makeClient(
        storage,
        (_, _) => failure('DB_UNAVAILABLE', 503),
      );
      await expectLater(client.logout(), throwsA(apiError));
      expect(storage.tokens, isNull);
    },
  );

  test('session restoration rotates the stored opaque refresh', () async {
    final storage = MemoryTokens();
    final client = makeClient(storage, (request, _) {
      expect(request.uri.path, '/api/auth/refresh');
      return reply(nextTokens);
    });
    expect(await client.restoreSession(), isTrue);
    expect(storage.tokens!.accessToken, 'new-access');
  });

  test('login keeps the same device ID when the username changes', () async {
    final storage = MemoryTokens();
    final attempts = <Map<String, dynamic>>[];
    final client = makeClient(storage, (request, bytes) {
      attempts.add(jsonDecode(utf8.decode(bytes)) as Map<String, dynamic>);
      return failure('INVALID_CREDENTIALS');
    });
    final auth = AuthApi(client: client);
    await expectLater(auth.login('unknown-one', 'wrong'), throwsA(apiError));
    await expectLater(auth.login('unknown-two', 'wrong'), throwsA(apiError));
    expect(attempts.map((body) => body['username']), [
      'unknown-one',
      'unknown-two',
    ]);
    expect(attempts.map((body) => body['device_id']).toSet(), {'a' * 64});
  });

  test(
    'device ID persists across storage instances and session cleanup',
    () async {
      FlutterSecureStorage.setMockInitialValues({});
      final storage = TokenStorage();
      final ids = await Future.wait(
        List.generate(10, (_) => storage.getDeviceId()),
      );
      final id = ids.first;
      expect(id, matches(RegExp(r'^[0-9a-f]{64}$')));
      expect(ids.toSet(), {id});
      await storage.saveTokens('access', 'refresh');
      await storage.clearAll();
      expect(await storage.readTokens(), isNull);
      expect(await TokenStorage().getDeviceId(), id);
      expect((await const FlutterSecureStorage().readAll())['device_id'], id);
    },
  );

  test(
    'secure storage writes a whole pair and supports existing installations',
    () async {
      FlutterSecureStorage.setMockInitialValues({
        'access_token': 'legacy-access',
        'refresh_token': 'legacy-refresh',
      });
      final storage = TokenStorage();
      expect((await storage.readTokens())!.refreshToken, 'legacy-refresh');
      await storage.saveTokens('next-access', 'next-refresh');
      final values = await const FlutterSecureStorage().readAll();
      expect(jsonDecode(values['auth_tokens']!), {
        'access_token': 'next-access',
        'refresh_token': 'next-refresh',
      });
      await storage.clearAll();
      expect(await storage.readTokens(), isNull);
    },
  );
}
