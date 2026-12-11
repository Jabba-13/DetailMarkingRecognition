import 'dart:convert';
import 'dart:io';
import 'dart:math';

import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:detail_marking_recognition/features/recognition/domain/recognition_result.dart';
import 'package:detail_marking_recognition/features/recognition/presentation/marking_modal_screen.dart';
import 'package:detail_marking_recognition/core/network/api_exception.dart';
import 'package:detail_marking_recognition/features/recognition/data/recognition_api.dart';
import 'package:detail_marking_recognition/features/recognition/domain/field_class.dart';
import 'package:detail_marking_recognition/features/recognition/domain/field_classes_response.dart';
import 'package:detail_marking_recognition/features/recognition/presentation/recognition_form_screen.dart';

class FormApi extends RecognitionApi {
  bool failSave = true;
  List<Map<String, dynamic>>? saved;

  @override
  Future<FieldClassesResponse> fetchFieldClasses() async =>
      FieldClassesResponse(
        items: [
          FieldClass(id: 29, name: 'Порядковый номер'),
          FieldClass(id: 47, name: 'Неизвестно'),
        ],
        unknownClassId: 47,
      );

  @override
  Future<void> confirmResult(
    String id,
    List<Map<String, dynamic>> fields,
  ) async {
    if (failSave) {
      failSave = false;
      throw ApiException(
        code: 'STORAGE_UNAVAILABLE',
        message: 'S3 недоступен',
        statusCode: 503,
      );
    }
    saved = fields;
  }
}

void main() {
  test(
    'recognition keeps zeroes, unreadable text and immutable original polygons',
    () {
      final result = RecognitionResult.fromJson({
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
          {
            'field_class_id': 47,
            'suggested_text': null,
            'polygon': [
              [60, 10],
              [90, 10],
              [90, 40],
              [60, 40],
            ],
          },
        ],
      });
      expect(result.detectedFields.first.suggestedText, '004218');
      expect(result.detectedFields.last.suggestedText, isNull);
      expect(result.expiresAt.isUtc, isTrue);
      expect(
        () => result.detectedFields.first.polygon.first[0] = 100,
        throwsUnsupportedError,
      );
    },
  );

  test('valid rotated and concave polygons match API restrictions', () {
    expect(
      isValidPolygon(
        [
          [10, 10],
          [50, 20],
          [45, 40],
          [5, 30],
        ],
        100,
        100,
      ),
      isTrue,
    );
    expect(
      isValidPolygon(
        [
          [0, 0],
          [10, 0],
          [5, 5],
          [10, 10],
          [0, 10],
        ],
        100,
        100,
      ),
      isTrue,
    );
  });

  final invalid = <String, List<List<double>>>{
    'crossing': [
      [0, 0],
      [10, 10],
      [0, 10],
      [10, 0],
    ],
    'zero area': [
      [0, 0],
      [5, 5],
      [10, 10],
    ],
    'repeated vertex': [
      [0, 0],
      [10, 0],
      [10, 10],
      [0, 0],
    ],
    'touching edge': [
      [0, 0],
      [10, 0],
      [10, 10],
      [5, 0],
      [0, 10],
    ],
    'outside image': [
      [0, 0],
      [101, 0],
      [10, 10],
    ],
    'not finite': [
      [0, 0],
      [10, double.nan],
      [10, 10],
    ],
    'negative': [
      [-1, 0],
      [10, 0],
      [10, 10],
    ],
  };
  for (final entry in invalid.entries) {
    test('rejects ${entry.key}', () {
      expect(isValidPolygon(entry.value, 100, 100), isFalse);
    });
  }

  testWidgets('opening and applying an OBB keeps its four rotated vertices', (
    tester,
  ) async {
    final directory = Directory.systemTemp.createTempSync('dmr-editor-');
    addTearDown(() => directory.deleteSync(recursive: true));
    final photo = File('${directory.path}/photo.png')
      ..writeAsBytesSync(
        base64Decode(
          'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVQIHWP4z8DwHwAFgAI/ScLbtAAAAABJRU5ErkJggg==',
        ),
      );
    final original = <List<double>>[
      [10, 10],
      [50, 20],
      [45, 40],
      [5, 30],
    ];
    List<List<double>>? saved;
    await tester.pumpWidget(
      MaterialApp(
        home: Builder(
          builder: (context) => Scaffold(
            body: TextButton(
              onPressed: () async {
                saved = await showDialog<List<List<double>>>(
                  context: context,
                  builder: (_) => MarkingModalScreen(
                    fieldIndex: 0,
                    imagePath: photo.path,
                    initialPolygon: original,
                    imageWidth: 100,
                    imageHeight: 100,
                  ),
                );
              },
              child: const Text('Открыть область'),
            ),
          ),
        ),
      ),
    );
    await tester.tap(find.text('Открыть область'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Применить'));
    await tester.pumpAndSettle();
    expect(saved, original);
    expect(identical(saved, original), isFalse);
  });

  testWidgets(
    'dragging a vertex edits the polygon without changing the source',
    (tester) async {
      final directory = Directory.systemTemp.createTempSync('dmr-drag-');
      addTearDown(() => directory.deleteSync(recursive: true));
      final photo = File('${directory.path}/photo.png')
        ..writeAsBytesSync(
          base64Decode(
            'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVQIHWP4z8DwHwAFgAI/ScLbtAAAAABJRU5ErkJggg==',
          ),
        );
      final original = <List<double>>[
        [10, 10],
        [50, 20],
        [45, 40],
        [5, 30],
      ];
      List<List<double>>? saved;
      await tester.pumpWidget(
        MaterialApp(
          home: Builder(
            builder: (context) => Scaffold(
              body: TextButton(
                onPressed: () async {
                  saved = await showDialog<List<List<double>>>(
                    context: context,
                    builder: (_) => MarkingModalScreen(
                      fieldIndex: 0,
                      imagePath: photo.path,
                      initialPolygon: original,
                      imageWidth: 100,
                      imageHeight: 100,
                    ),
                  );
                },
                child: const Text('Открыть область'),
              ),
            ),
          ),
        ),
      );
      await tester.tap(find.text('Открыть область'));
      await tester.pumpAndSettle();
      final bounds = tester.getRect(
        find.byKey(const ValueKey('polygon-editor')),
      );
      final scale = min(bounds.width / 100, bounds.height / 100);
      final origin =
          bounds.topLeft +
          Offset(
            (bounds.width - 100 * scale) / 2,
            (bounds.height - 100 * scale) / 2,
          );
      final gesture = await tester.startGesture(
        origin + Offset(10, 10) * scale,
      );
      await gesture.moveBy(const Offset(15, -20));
      await gesture.moveBy(const Offset(10, -5));
      await gesture.up();
      await tester.pump();
      await tester.tap(find.text('Применить'));
      await tester.pumpAndSettle();
      expect(saved, isNotNull);
      expect(saved!.first, isNot(original.first));
      expect(saved!.skip(1), original.skip(1));
      expect(original.first, [10, 10]);
      expect(isValidPolygon(saved!, 100, 100), isTrue);
    },
  );

  testWidgets(
    'form preserves edits after a failed save and sends real class IDs',
    (tester) async {
      final directory = Directory.systemTemp.createTempSync('dmr-form-');
      addTearDown(() => directory.deleteSync(recursive: true));
      final photo = File('${directory.path}/photo.png')
        ..writeAsBytesSync(
          base64Decode(
            'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVQIHWP4z8DwHwAFgAI/ScLbtAAAAABJRU5ErkJggg==',
          ),
        );
      final api = FormApi();
      final result = RecognitionResult(
        recognitionId: 'a2bf777f-b359-4606-acf7-e6977890e707',
        expiresAt: DateTime.utc(2026, 12, 11, 12, 15),
        imageWidth: 100,
        imageHeight: 100,
        detectedFields: [
          DetectedField(
            fieldClassId: 29,
            suggestedText: '000007',
            polygon: [
              [10, 10],
              [50, 20],
              [45, 40],
              [5, 30],
            ],
          ),
        ],
      );
      bool? saved;
      await tester.pumpWidget(
        MaterialApp(
          home: Builder(
            builder: (context) => Scaffold(
              body: TextButton(
                onPressed: () async {
                  saved = await Navigator.push<bool>(
                    context,
                    MaterialPageRoute(
                      builder: (_) => RecognitionFormScreen(
                        imagePath: photo.path,
                        result: result,
                        api: api,
                      ),
                    ),
                  );
                },
                child: const Text('Открыть форму'),
              ),
            ),
          ),
        ),
      );
      await tester.tap(find.text('Открыть форму'));
      await tester.pumpAndSettle();
      expect(find.text('Порядковый номер'), findsOneWidget);
      await tester.ensureVisible(find.byType(TextField));
      await tester.enterText(find.byType(TextField), ' 004218 ');
      await tester.tap(find.text('Подтвердить и сохранить'));
      await tester.pumpAndSettle();
      expect(find.text('Ошибка сохранения'), findsOneWidget);
      await tester.tap(find.text('К форме'));
      await tester.pumpAndSettle();
      expect(find.text(' 004218 '), findsOneWidget);
      await tester.tap(find.text('Подтвердить и сохранить'));
      await tester.pumpAndSettle();
      expect(saved, isTrue);
      expect(api.saved!.single['field_class_id'], 29);
      expect(api.saved!.single['confirmed_text'], ' 004218 ');
      expect(result.detectedFields.single.suggestedText, '000007');
      expect(result.detectedFields.single.polygon, [
        [10, 10],
        [50, 20],
        [45, 40],
        [5, 30],
      ]);
    },
  );
}
