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

  Future<void> start(WidgetTester tester, {required bool restore}) async {
    final storage = MemoryTokens();
    if (!restore) storage.tokens = null;
    final requests = <String>[];
    final client = makeClient(storage, (options, _) {
      requests.add(options.uri.path);
      return reply(nextTokens);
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
    expect(find.text('Распознать'), findsOneWidget);
    expect(find.text('История'), findsOneWidget);
    expect(Navigator.canPop(tester.element(find.byType(HomeScreen))), isFalse);
    expect(camera.opened, 0);
  }

  testWidgets('А49: главная после входа', (tester) async {
    await start(tester, restore: false);
    await tester.tap(find.text('История'));
    await tester.pumpAndSettle();
    expect(find.text('Просмотр истории пока недоступен.'), findsOneWidget);
    expect(find.byType(HomeScreen), findsOneWidget);
    expect(camera.opened, 0);
  });

  testWidgets('А50: главная после восстановления сеанса', (tester) async {
    await start(tester, restore: true);
    expect(find.byType(LoginScreen), findsNothing);
  });

  testWidgets('А51: переход к съёмке и возврат на главную', (tester) async {
    await tester.pumpWidget(const MaterialApp(home: HomeScreen()));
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
