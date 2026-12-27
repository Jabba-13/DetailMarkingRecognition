import 'dart:convert';

import 'package:camera_platform_interface/camera_platform_interface.dart';
import 'package:detail_marking_recognition/features/auth/data/auth_api.dart';
import 'package:detail_marking_recognition/features/auth/presentation/login_screen.dart';
import 'package:detail_marking_recognition/features/camera/presentation/camera_screen.dart';
import 'package:detail_marking_recognition/features/home/presentation/home_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import '../api_client_test.dart'
    show MemoryTokens, makeClient, nextTokens, reply;
import 'camera_controls_test.dart' show CameraStub;

void main() {
  late CameraStub camera;

  setUp(() {
    final original = CameraPlatform.instance;
    camera = CameraStub();
    CameraPlatform.instance = camera;
    addTearDown(() => CameraPlatform.instance = original);
  });

  Future<List<String>> start(
    WidgetTester tester, {
    required bool restore,
    String login = 'user.demo',
  }) async {
    final storage = MemoryTokens();
    if (!restore) storage.tokens = null;
    final requests = <String>[];
    final client = makeClient(storage, (options, _) {
      requests.add(options.uri.path);
      if (options.uri.path == '/api/recognitions/history') {
        expect(options.method, 'GET');
        expect(options.headers['Authorization'], 'Bearer new-access');
        return reply({'items': []});
      }
      final payload = base64Url
          .encode(utf8.encode(jsonEncode({'ad_login': login})))
          .replaceAll('=', '');
      return reply(
        restore
            ? {...nextTokens, 'access_token': 'header.$payload.signature'}
            : {...nextTokens, 'ad_login': login},
      );
    });
    await tester.pumpWidget(
      MaterialApp(
        home: LoginScreen(authApi: AuthApi(client: client)),
      ),
    );
    await tester.pumpAndSettle();
    if (!restore) {
      await tester.enterText(find.byType(TextField).first, 'operator');
      await tester.enterText(find.byType(TextField).last, 'sample');
      await tester.ensureVisible(find.text('Войти'));
      await tester.tap(find.text('Войти'));
      await tester.pumpAndSettle();
    }
    expect(requests, [restore ? '/api/auth/refresh' : '/api/auth/login']);
    expect(find.byType(HomeScreen), findsOneWidget);
    expect(find.text('Главная'), findsOneWidget);
    expect(find.text(login), findsOneWidget);
    expect(find.text('Выйти'), findsOneWidget);
    expect(find.text('Распознать'), findsOneWidget);
    expect(find.text('История'), findsOneWidget);
    expect(Navigator.canPop(tester.element(find.byType(HomeScreen))), isFalse);
    expect(camera.opened, 0);
    return requests;
  }

  testWidgets('А49: главная после входа', (tester) async {
    final requests = await start(tester, restore: false);
    await tester.tap(find.text('История'));
    await tester.pumpAndSettle();
    expect(requests, ['/api/auth/login', '/api/recognitions/history']);
    expect(find.text('История распознаваний'), findsOneWidget);
    expect(
      find.text('У вас пока нет результатов распознавания.'),
      findsOneWidget,
    );
    await tester.tap(find.text('Закрыть'));
    await tester.pumpAndSettle();
    expect(find.byType(AlertDialog), findsNothing);
    expect(find.byType(HomeScreen), findsOneWidget);
    expect(camera.opened, 0);
  });

  testWidgets('А50: главная после восстановления сеанса', (tester) async {
    await start(tester, restore: true);
    expect(find.byType(LoginScreen), findsNothing);
  });

  testWidgets('Отмена выхода оставляет пользователя на главной', (
    tester,
  ) async {
    final requests = await start(tester, restore: false);
    await tester.tap(find.text('Выйти'));
    await tester.pumpAndSettle();
    expect(find.text('Выход из системы'), findsOneWidget);
    await tester.tap(find.text('Отмена'));
    await tester.pumpAndSettle();
    expect(find.text('user.demo'), findsOneWidget);
    expect(requests, ['/api/auth/login']);
  });

  testWidgets('Подтверждённый выход с главной завершает сеанс', (tester) async {
    final requests = await start(tester, restore: true);
    await tester.tap(find.text('Выйти'));
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(ElevatedButton, 'Выйти'));
    await tester.pumpAndSettle();
    expect(requests, ['/api/auth/refresh', '/api/auth/logout']);
    expect(find.byType(LoginScreen), findsOneWidget);
    expect(find.text('user.demo'), findsNothing);
    expect(Navigator.canPop(tester.element(find.byType(LoginScreen))), isFalse);
  });

  testWidgets('Длинный логин не вытесняет кнопку выхода', (tester) async {
    tester.view.physicalSize = const Size(320, 640);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    await start(tester, restore: true, login: 'operator.' * 20);
    expect(tester.takeException(), isNull);
    await tester.tap(find.text('Выйти'));
    await tester.pumpAndSettle();
    expect(find.text('Отмена'), findsOneWidget);
  });

  testWidgets('А51: переход к съёмке и возврат на главную', (tester) async {
    await tester.pumpWidget(MaterialApp(home: HomeScreen(authApi: AuthApi())));
    expect(camera.opened, 0);
    final position = tester.getCenter(find.text('Распознать'));
    await tester.tapAt(position);
    await tester.tapAt(position);
    await tester.pumpAndSettle();
    expect(find.byType(CameraScreen), findsOneWidget);
    expect(camera.opened, 1);
    await tester.pageBack();
    await tester.pumpAndSettle();
    expect(find.byType(HomeScreen), findsOneWidget);
    expect(find.byType(CameraScreen), findsNothing);
  });
}
