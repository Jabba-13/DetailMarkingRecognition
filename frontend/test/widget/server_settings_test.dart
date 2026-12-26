import 'package:detail_marking_recognition/core/network/api_client.dart';
import 'package:detail_marking_recognition/features/auth/data/auth_api.dart';
import 'package:detail_marking_recognition/features/auth/presentation/login_screen.dart';
import 'package:detail_marking_recognition/features/auth/presentation/server_dialog.dart';
import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_svg/flutter_svg.dart';
import 'package:flutter_test/flutter_test.dart';

import '../api_client_test.dart' show ApiAdapter, reply;

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  testWidgets('долгое нажатие, проверка, отмена и смена адреса', (t) async {
    FlutterSecureStorage.setMockInitialValues({});
    final requests = <RequestOptions>[];
    final dio = Dio(BaseOptions(baseUrl: 'http://old.test:28000/api'));
    dio.httpClientAdapter = ApiAdapter((request, _) {
      requests.add(request);
      return reply({'status': 'ok'});
    });
    final client = ApiClient(dio: dio);
    await t.pumpWidget(
      MaterialApp(
        home: LoginScreen(authApi: AuthApi(client: client)),
      ),
    );
    await t.pumpAndSettle();
    await t.enterText(find.byType(TextField).first, 'operator');
    await t.enterText(find.byType(TextField).last, 'password');
    await t.longPress(find.byType(SvgPicture));
    await t.pumpAndSettle();
    final input = find.descendant(
      of: find.byType(ServerDialog),
      matching: find.byType(TextField),
    );
    await t.enterText(input, '192.168.1.105:28000');
    await t.tap(find.text('Проверить'));
    await t.pumpAndSettle();
    expect(find.text('Сервер доступен'), findsOneWidget);
    await t.tap(find.text('Отмена'));
    await t.pumpAndSettle();
    expect(client.serverAddress, 'http://old.test:28000');
    expect(find.byIcon(Icons.dns_outlined), findsNothing);
    expect(find.text(client.serverAddress), findsNothing);
    await t.tap(find.byType(SvgPicture));
    await t.pumpAndSettle();
    expect(find.byType(ServerDialog), findsNothing);
    await t.longPress(find.byType(SvgPicture));
    await t.pumpAndSettle();
    await t.enterText(input, 'dmr.lan:99999');
    await t.tap(find.text('Сохранить'));
    await t.pumpAndSettle();
    expect(find.textContaining('Введите IP или домен'), findsOneWidget);
    expect(client.serverAddress, 'http://old.test:28000');
    await t.enterText(input, 'dmr.lan');
    await t.tap(find.text('Сохранить'));
    await t.pumpAndSettle();
    expect(client.serverAddress, 'http://dmr.lan:28000');
    expect(find.text(client.serverAddress), findsNothing);
    expect(find.byType(ServerDialog), findsNothing);
    for (final field in t.widgetList<TextField>(find.byType(TextField))) {
      expect(field.controller!.text, isEmpty);
    }
    expect(requests.single.uri.path, '/health');
  });
}
