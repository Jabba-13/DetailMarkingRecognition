import 'dart:async';

import 'package:detail_marking_recognition/core/network/api_client.dart';
import 'package:detail_marking_recognition/core/network/api_exception.dart';
import 'package:detail_marking_recognition/core/storage/token_storage.dart';
import 'package:detail_marking_recognition/features/auth/data/auth_api.dart';
import 'package:dio/dio.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';

import '../api_client_test.dart' show ApiAdapter, nextTokens, reply;

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  late ApiClient client;
  late TokenStorage storage;
  late List<RequestOptions> requests;

  ApiClient createClient({Object? health}) {
    final dio = Dio(BaseOptions(baseUrl: 'http://old.test:28000/api'));
    dio.httpClientAdapter = ApiAdapter((request, _) {
      requests.add(request);
      if (request.uri.path == '/health') {
        return reply(health ?? {'status': 'ok'});
      }
      return reply(nextTokens);
    });
    return ApiClient(dio: dio, storage: TokenStorage());
  }

  setUp(() {
    FlutterSecureStorage.setMockInitialValues({});
    requests = [];
    storage = TokenStorage();
    client = createClient();
  });

  test('адрес стенда и полный URL приводятся к одному префиксу API', () {
    for (final entry in {
      ' 192.168.1.105 ': 'http://192.168.1.105:28000/api',
      'dmr.lan:4563': 'http://dmr.lan:4563/api',
      'dmr.lan:80': 'http://dmr.lan/api',
      'https://DMR.example.org/api/': 'https://dmr.example.org/api',
      'https://dmr.lan:4443': 'https://dmr.lan:4443/api',
      'http://127.0.0.1:28000/api': 'http://127.0.0.1:28000/api',
    }.entries) {
      expect(ApiClient.serverUrl(entry.key), entry.value);
    }
  });

  test('ошибочные адреса не сохраняются', () async {
    for (final value in [
      '',
      'http://',
      '192.168.0.300',
      'host:0',
      'host:',
      'host:70000',
      'http://u:p@server',
      'server/api?x=1',
      'host/path',
      'wrong host',
      'file:///local',
      'https://host/#x',
    ]) {
      await expectLater(
        client.changeServer(value),
        throwsFormatException,
        reason: value,
      );
    }
    expect(await storage.readServer(), isNull);
    expect(client.serverAddress, 'http://old.test:28000');
  });

  test('проверка адреса не передаёт токены и не меняет подключение', () async {
    await storage.saveTokens('access', 'refresh');
    expect(await client.checkServer('dmr.lan:28000'), isTrue);
    final request = requests.single;
    expect(request.uri.toString(), 'http://dmr.lan:28000/health');
    expect(request.headers.containsKey('Authorization'), isFalse);
    expect(request.followRedirects, isFalse);
    expect(request.data, isNull);
    expect(await storage.getRefreshToken(), 'refresh');
    expect(await client.changeServer('old.test'), isFalse);
    expect(await storage.getAccessToken(), 'access');
    expect(
      await createClient(health: {'status': 'failed'}).checkServer('dmr.lan'),
      isFalse,
    );
  });

  test('после обновления токены без адреса не уходят на сервер', () async {
    await storage.saveTokens('legacy-access', 'legacy-refresh');
    await client.loadServer();
    expect(await client.restoreSession(), isFalse);
    expect(requests, isEmpty);
    expect(await storage.readServer(), 'http://old.test:28000/api');

    await storage.saveTokens('access', 'refresh');
    final restarted = createClient();
    await restarted.loadServer();
    expect(await restarted.restoreSession(), isTrue);
    expect(requests.single.uri.path, '/api/auth/refresh');
    expect(requests.single.data['refresh_token'], 'refresh');
  });

  test('новый сервер используется после перезапуска и выхода', () async {
    await storage.saveTokens('access', 'refresh');
    final device = await storage.getDeviceId();
    expect(await client.changeServer('dmr.lan'), isTrue);
    expect(await storage.readTokens(), isNull);
    expect(await storage.getDeviceId(), device);
    final restored = createClient();
    await restored.loadServer();
    expect(await restored.restoreSession(), isFalse);
    expect(requests, isEmpty);
    await AuthApi(client: restored).login('operator', 'sample');
    await restored.get('/field-classes');
    await restored.logout();
    expect(requests.map((r) => r.uri.host), ['dmr.lan', 'dmr.lan', 'dmr.lan']);
    expect(requests.first.uri.path, '/api/auth/login');
    expect(requests[1].headers['Authorization'], 'Bearer new-access');
    expect(await storage.readServer(), 'http://dmr.lan:28000/api');
  });

  test(
    'запоздавшее обновление сеанса не переносит токены на другой сервер',
    () async {
      final started = Completer<void>();
      final response = Completer<ResponseBody>();
      final dio = Dio(BaseOptions(baseUrl: 'http://old.test/api'));
      dio.httpClientAdapter = ApiAdapter((_, _) {
        started.complete();
        return response.future;
      });
      final changing = ApiClient(dio: dio, storage: storage);
      await storage.saveTokens('a', 'r');
      final restore = changing.restoreSession();
      await started.future;
      await changing.changeServer('other.test');
      response.complete(reply(nextTokens));
      await expectLater(
        restore,
        throwsA(
          isA<ApiException>().having((e) => e.code, 'code', 'SESSION_CHANGED'),
        ),
      );
      expect(await storage.readTokens(), isNull);
    },
  );
}
