import 'dart:async';
import 'dart:io';

import 'package:detail_marking_recognition/core/network/api_exception.dart';
import 'package:detail_marking_recognition/features/camera/presentation/photo_preview_screen.dart';
import 'package:detail_marking_recognition/features/recognition/data/recognition_api.dart';
import 'package:detail_marking_recognition/features/recognition/domain/recognition_result.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

class PreviewApi extends RecognitionApi {
  final photos = <String>[];
  final pending = Completer<RecognitionResult>();

  @override
  Future<RecognitionResult> recognize(File photo) {
    photos.add(photo.path);
    return pending.future;
  }
}

void main() {
  late PreviewApi api;
  const photo = 'test/fixtures/part.png';

  Future<void> openPreview(WidgetTester tester) async {
    api = PreviewApi();
    await tester.pumpWidget(
      MaterialApp(
        home: const Scaffold(body: Text('Камера')),
        routes: {
          '/preview': (_) => PhotoPreviewScreen(imagePath: photo, api: api),
        },
        initialRoute: '/preview',
      ),
    );
    await tester.pumpAndSettle();
  }

  testWidgets('reshoot returns to camera without uploading', (tester) async {
    await openPreview(tester);
    await tester.tap(find.text('Переснять'));
    await tester.pumpAndSettle();

    expect(find.text('Камера'), findsOneWidget);
    expect(api.photos, isEmpty);
  });

  testWidgets('one request per shot and reshoot on empty detection', (
    tester,
  ) async {
    await openPreview(tester);
    await tester.tap(find.text('Распознать'));
    await tester.tap(find.text('Распознать'));
    await tester.pump();

    expect(find.byType(CircularProgressIndicator), findsOneWidget);
    expect(api.photos, [photo]);
    await tester.binding.handlePopRoute();
    await tester.pump();
    expect(find.text('Предпросмотр'), findsOneWidget);

    api.pending.completeError(
      ApiException(code: ApiException.noFieldsDetected, message: 'Нет полей'),
    );
    await tester.pumpAndSettle();
    expect(find.byType(CircularProgressIndicator), findsNothing);
    expect(find.text('Маркировка не найдена'), findsOneWidget);
    await tester.tap(find.text('К съёмке'));
    await tester.pumpAndSettle();

    expect(find.text('Камера'), findsOneWidget);
    expect(api.photos, hasLength(1));
  });
}
