import 'package:flutter/services.dart';

import 'dart:io';

import 'package:detail_marking_recognition/core/network/api_client.dart';
import 'package:detail_marking_recognition/core/network/api_exception.dart';
import 'package:detail_marking_recognition/features/auth/presentation/login_screen.dart';
import 'package:detail_marking_recognition/features/camera/presentation/photo_preview_screen.dart';
import 'package:detail_marking_recognition/features/recognition/data/recognition_api.dart';
import 'package:detail_marking_recognition/features/recognition/domain/recognition_result.dart';
import 'package:detail_marking_recognition/main.dart' as app;
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

const imagePath = 'test/fixtures/field.png';

class PreviewApi extends RecognitionApi {
  PreviewApi(this.failure);
  final Object failure;
  final paths = <String>[];
  @override
  Future<RecognitionResult> recognize(File photo) async {
    paths.add(photo.path);
    throw failure;
  }
}

Future<void> tap(WidgetTester t, String label) async {
  final button = find.text(label);
  await t.ensureVisible(button);
  await t.tap(button);
  await t.pumpAndSettle();
}

Future<void> openPreview(WidgetTester t, PreviewApi api) async {
  await t.pumpWidget(
    MaterialApp(
      home: PhotoPreviewScreen(imagePath: imagePath, api: api),
    ),
  );
  await t.pumpAndSettle();
}

void main() {
  setUp(() => FlutterSecureStorage.setMockInitialValues({}));
  for (final (id, code, title) in [
    ('Б67', ApiException.imageTooLarge, 'Файл слишком большой'),
    ('Б67', ApiException.unsupportedImage, 'Неподдерживаемый формат'),
    ('Б68', ApiException.ocrUnavailable, 'Сервис распознавания недоступен'),
    ('Б68', ApiException.recognitionTimeout, 'Превышено время ожидания'),
    ('Б69', ApiException.networkError, 'Нет связи с сервером'),
    ('Б69', ApiException.networkTimeout, 'Нет связи с сервером'),
    ('Б70', 'OTHER', 'Ошибка распознавания'),
    ('Б70', null, 'Ошибка распознавания'),
  ]) {
    testWidgets('$id: ответ на отправку фотографии, $code', (t) async {
      final api = PreviewApi(
        code == null
            ? StateError('bad response')
            : ApiException(code: code, message: 'Ошибка'),
      );
      await openPreview(t, api);
      await tap(t, 'Распознать');
      expect(find.text(title), findsOneWidget);
      expect(find.byType(CircularProgressIndicator), findsNothing);
      if (code == ApiException.networkError ||
          code == ApiException.networkTimeout) {
        await tap(t, 'Повторить');
        expect(api.paths, [imagePath, imagePath]);
        expect(find.text(title), findsOneWidget);
      }
      await tap(t, 'К фото');
      expect(find.byType(AlertDialog), findsNothing);
      expect(find.text('Распознать'), findsOneWidget);
    });
  }
  testWidgets('Б71–Б73: выход, проверка формы входа и потеря сеанса', (
    t,
  ) async {
    final client = ApiClient();
    final previous = client.onAuthLost;
    addTearDown(() => client.onAuthLost = previous);
    final messenger = t.binding.defaultBinaryMessenger;
    messenger.setMockMethodCallHandler(
      SystemChannels.platform,
      (call) async => null,
    );
    addTearDown(
      () => messenger.setMockMethodCallHandler(SystemChannels.platform, null),
    );
    await t.pumpWidget(const SizedBox.shrink());
    await app.main();
    await t.pump();
    await t.pumpAndSettle();
    expect(find.byType(LoginScreen), findsOneWidget);
    final nav = app.navigatorKey.currentState!;
    final api = PreviewApi(StateError('unexpected request'));
    nav.push(
      MaterialPageRoute<void>(
        builder: (_) => PhotoPreviewScreen(imagePath: imagePath, api: api),
      ),
    );
    await t.pumpAndSettle();
    await tap(t, 'Выход');
    await tap(t, 'Отмена');
    expect(find.byType(PhotoPreviewScreen), findsOneWidget);
    await tap(t, 'Выход');
    await tap(t, 'Выйти');
    expect(find.byType(LoginScreen), findsOneWidget);
    expect(find.byType(PhotoPreviewScreen, skipOffstage: false), findsNothing);
    expect(api.paths, isEmpty);
    final password = find.byType(EditableText).last;
    await t.enterText(password, 'sample');
    expect(t.widget<EditableText>(password).obscureText, isTrue);
    await t.tap(find.byTooltip('Показать пароль'));
    await t.pumpAndSettle();
    expect(t.widget<EditableText>(password).obscureText, isFalse);
    await t.tap(find.byTooltip('Скрыть пароль'));
    await t.pumpAndSettle();
    expect(t.widget<EditableText>(password).obscureText, isTrue);
    expect(t.widget<EditableText>(password).controller.text, 'sample');
    await tap(t, 'Войти');
    expect(find.text('Заполните логин и пароль.'), findsOneWidget);
    nav.pop();
    await t.pumpAndSettle();
    nav.push(
      MaterialPageRoute<void>(
        builder: (_) => const Scaffold(body: Text('Защищённый экран')),
      ),
    );
    await t.pumpAndSettle();
    expect(nav.canPop(), isTrue);
    client.onAuthLost!();
    await t.pumpAndSettle();
    expect(find.byType(LoginScreen), findsOneWidget);
    expect(nav.canPop(), isFalse);
    expect(find.text('Защищённый экран', skipOffstage: false), findsNothing);
  });
}
