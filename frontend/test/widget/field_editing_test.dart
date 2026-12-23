import 'dart:ui' as ui;
import 'dart:math';

import 'package:detail_marking_recognition/core/network/api_exception.dart';
import 'package:detail_marking_recognition/features/recognition/data/recognition_api.dart';
import 'package:detail_marking_recognition/features/recognition/domain/field_class.dart';
import 'package:detail_marking_recognition/features/recognition/domain/field_classes_response.dart';
import 'package:detail_marking_recognition/features/recognition/domain/recognition_result.dart';
import 'package:detail_marking_recognition/features/recognition/presentation/recognition_form_screen.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

const imagePath = 'test/fixtures/field.png';
const save = 'Подтвердить и сохранить';
const square = <List<double>>[
  [20, 20],
  [80, 20],
  [80, 80],
  [20, 80],
];

class CropCanvas extends Fake implements ui.Canvas {
  ui.Rect? source;
  @override
  void drawImageRect(ui.Image image, ui.Rect src, ui.Rect dst, ui.Paint paint) {
    source = src;
  }
}

class ReviewApi extends RecognitionApi {
  bool offline = false;
  bool extended = false;
  int loads = 0;
  Object? failure;
  final submissions = <List<Map<String, dynamic>>>[];

  @override
  Future<FieldClassesResponse> fetchFieldClasses() async {
    loads++;
    if (offline)
      throw ApiException(code: 'NETWORK_ERROR', message: 'Нет связи');
    return FieldClassesResponse(
      items: [
        FieldClass(id: 11, name: 'Артикул'),
        FieldClass(id: 29, name: 'Номер'),
        FieldClass(id: 47, name: 'Неизвестно'),
        if (extended)
          for (var i = 1; i <= 4; i++) FieldClass(id: 70 + i, name: 'Серия $i'),
      ],
      unknownClassId: 47,
    );
  }

  @override
  Future<void> confirmResult(
    String id,
    List<Map<String, dynamic>> fields,
  ) async {
    expect(id, 'shot');
    submissions.add(fields);
    if (failure != null) throw failure!;
  }
}

Future<void> tap(WidgetTester t, String label) async {
  final button = find.text(label);
  await t.ensureVisible(button);
  await t.tap(button);
  await t.pumpAndSettle();
}

Future<void> openForm(
  WidgetTester t,
  ReviewApi api, {
  List<List<double>> polygon = square,
}) async {
  await t.binding.setSurfaceSize(const Size(520, 1150));
  addTearDown(() => t.binding.setSurfaceSize(null));
  final result = RecognitionResult(
    recognitionId: 'shot',
    expiresAt: DateTime.utc(2030),
    imageWidth: 100,
    imageHeight: 100,
    detectedFields: [
      DetectedField(fieldClassId: 11, suggestedText: 'А.007', polygon: polygon),
    ],
  );
  await t.pumpWidget(
    MaterialApp(
      home: const Scaffold(body: Text('Снимок')),
      initialRoute: '/result',
      routes: {
        '/result': (_) => RecognitionFormScreen(
          imagePath: imagePath,
          result: result,
          api: api,
        ),
      },
    ),
  );
  await t.pumpAndSettle();
}

void main() {
  testWidgets('Б52: выбор класса из короткого справочника', (t) async {
    final api = ReviewApi();
    await openForm(t, api);
    await tap(t, 'Артикул');
    expect(find.byIcon(Icons.search), findsNothing);
    await tap(t, 'Номер');
    await tap(t, save);
    expect(api.submissions.single.single, {
      'field_class_id': 29,
      'confirmed_text': 'А.007',
      'polygon': square,
    });
  });

  testWidgets('Б53: поиск нового класса без учёта регистра', (t) async {
    final api = ReviewApi()..extended = true;
    await openForm(t, api);
    await tap(t, 'Артикул');
    final search = find.descendant(
      of: find.byType(AlertDialog),
      matching: find.byType(TextField),
    );
    await t.enterText(search, 'нет совпадений');
    await t.pump();
    expect(find.text('Ничего не найдено'), findsOneWidget);
    await t.enterText(search, ' сеРия 4 ');
    await t.pump();
    expect(find.text('Серия 3'), findsNothing);
    await tap(t, 'Серия 4');
    await tap(t, save);
    expect(api.submissions.single.single['field_class_id'], 74);
  });

  for (final close in [true, false]) {
    testWidgets('Б54: отмена выбора класса, крестик=$close', (t) async {
      final api = ReviewApi();
      await openForm(t, api);
      await tap(t, 'Артикул');
      if (close) {
        await t.tap(
          find.descendant(
            of: find.byType(AlertDialog),
            matching: find.byIcon(Icons.close),
          ),
        );
        await t.pumpAndSettle();
      } else {
        await tap(t, 'Отмена');
      }
      await tap(t, save);
      expect(api.submissions.single.single['field_class_id'], 11);
    });
  }

  for (final retry in [true, false]) {
    testWidgets('Б55: восстановление справочника через диалог=$retry', (
      t,
    ) async {
      final api = ReviewApi()..offline = true;
      await openForm(t, api);
      expect(find.text('Не удалось загрузить классы полей'), findsOneWidget);
      api.offline = false;
      if (retry) {
        await tap(t, 'Повторить');
      } else {
        await tap(t, 'К форме');
        await tap(t, 'Загрузить классы полей');
      }
      expect(api.loads, 2);
      expect(find.text('Артикул'), findsOneWidget);
      expect(find.text('А.007'), findsOneWidget);
    });
  }

  testWidgets('Б56: добавление поля с неизвестным классом', (t) async {
    final api = ReviewApi();
    await openForm(t, api);
    await tap(t, 'Добавить поле');
    await tap(t, 'Применить');
    expect(find.byType(TextField), findsNWidgets(2));
    expect(
      t.widget<TextField>(find.byType(TextField).last).controller!.text,
      isEmpty,
    );
    await t.enterText(find.byType(TextField).last, 'МАТ 20');
    await tap(t, save);
    expect(api.submissions.single.last, {
      'field_class_id': 47,
      'confirmed_text': 'МАТ 20',
      'polygon': [
        [10, 10],
        [50, 10],
        [50, 30],
        [10, 30],
      ],
    });
  });

  testWidgets('Б57: форму без полей отправить нельзя', (t) async {
    final api = ReviewApi();
    await openForm(t, api);
    await t.tap(find.byIcon(Icons.close));
    await t.pumpAndSettle();
    await tap(t, save);
    expect(find.text('Добавьте хотя бы одно поле.'), findsOneWidget);
    await tap(t, 'Назад');
    expect(api.submissions, isEmpty);
    expect(find.byType(TextField), findsNothing);
  });

  for (final text in ['   ', 'а' * 4097]) {
    testWidgets('Б58: проверка текста длиной ${text.length}', (t) async {
      final api = ReviewApi();
      await openForm(t, api);
      await t.enterText(find.byType(TextField), text);
      await tap(t, save);
      if (text.length > 4096) {
        expect(api.submissions.single.single['confirmed_text'], 'а' * 4096);
        return;
      }
      expect(find.textContaining('от 1 до 4096'), findsOneWidget);
      await tap(t, 'Назад');
      expect(api.submissions, isEmpty);
    });
  }

  testWidgets('Б59: контур за пределами фотографии', (t) async {
    final api = ReviewApi();
    await openForm(
      t,
      api,
      polygon: const [
        [0, 0],
        [110, 0],
        [0, 20],
      ],
    );
    await tap(t, save);
    expect(find.textContaining('некорректная область'), findsOneWidget);
    await tap(t, 'Назад');
    expect(api.submissions, isEmpty);
  });

  for (final entry in {
    ApiException.resultAlreadyConfirmed: 'Результат уже подтверждён',
    ApiException.recognitionNotFound: 'Операция устарела',
    ApiException.validationError: 'Ошибка проверки данных',
  }.entries) {
    testWidgets('Б60: ${entry.key} при подтверждении', (t) async {
      final api = ReviewApi()
        ..failure = ApiException(code: entry.key, message: 'Ошибка');
      await openForm(t, api);
      await tap(t, save);
      expect(find.text(entry.value), findsOneWidget);
      await tap(t, 'Назад');
      expect(
        find.byType(RecognitionFormScreen),
        entry.key == ApiException.recognitionNotFound
            ? findsNothing
            : findsOneWidget,
      );
      expect(api.submissions, hasLength(1));
    });
  }

  testWidgets('Б61: повтор после исключения при сохранении', (t) async {
    final api = ReviewApi()..failure = StateError('write failed');
    await openForm(t, api);
    await t.enterText(find.byType(TextField), '008');
    await tap(t, save);
    expect(find.text('Ошибка сохранения'), findsOneWidget);
    api.failure = null;
    await tap(t, 'Повторить');
    expect(api.submissions, hasLength(2));
    expect(api.submissions.last, api.submissions.first);
    expect(api.submissions.last.single['confirmed_text'], '008');
    expect(find.text('Снимок'), findsOneWidget);
  });

  testWidgets('Б62: добавление и удаление вершины', (t) async {
    final api = ReviewApi();
    await openForm(t, api);
    await tap(t, 'Область');
    await tap(t, 'Добавить вершину');
    await tap(t, 'Удалить вершину');
    await tap(t, 'Применить');
    await tap(t, save);
    expect(api.submissions.single.single['polygon'], square);
  });

  testWidgets('Б63: сброс и отмена новой области', (t) async {
    final api = ReviewApi();
    await openForm(t, api);
    await tap(t, 'Область');
    await tap(t, 'Добавить вершину');
    await tap(t, 'Сбросить');
    await tap(t, 'Применить');
    await tap(t, 'Добавить поле');
    await t.tap(find.byIcon(Icons.close).last);
    await t.pumpAndSettle();
    await tap(t, save);
    expect(api.submissions.single.single['polygon'], square);
  });

  testWidgets('Б64: перенос области до края снимка', (t) async {
    final api = ReviewApi();
    await openForm(t, api);
    await tap(t, 'Область');
    final editor = find.byKey(const ValueKey('polygon-editor'));
    final rect = t.getRect(editor);
    final size = min(rect.width, rect.height);
    await t.dragFrom(rect.center, Offset(size * 0.4, 0));
    await t.pumpAndSettle();
    await tap(t, 'Применить');
    await tap(t, save);
    expect(api.submissions.single.single['polygon'], [
      [40, 20],
      [100, 20],
      [100, 80],
      [40, 80],
    ]);
  });

  testWidgets('Б65: пересекающиеся рёбра в редакторе', (t) async {
    final api = ReviewApi();
    await openForm(
      t,
      api,
      polygon: const [
        [0, 0],
        [90, 90],
        [0, 90],
        [90, 0],
      ],
    );
    await tap(t, 'Область');
    await tap(t, 'Применить');
    expect(find.textContaining('ненулевую площадь'), findsOneWidget);
    expect(api.submissions, isEmpty);
  });

  testWidgets('Б66: показ фрагмента фотографии', (t) async {
    final api = ReviewApi();
    await openForm(t, api);
    final crops = find.descendant(
      of: find.byType(ClipRRect),
      matching: find.byWidgetPredicate(
        (w) => w is CustomPaint && w.painter != null,
      ),
    );
    for (int i = 0; i < 60 && crops.evaluate().isEmpty; i++) {
      await t.runAsync(() async {
        await Future<void>.delayed(const Duration(milliseconds: 20));
      });
      await t.pump();
    }
    expect(crops, findsOneWidget);
    final canvas = CropCanvas();
    t.widget<CustomPaint>(crops).painter!.paint(canvas, t.getSize(crops));
    expect(canvas.source, const Rect.fromLTRB(20, 20, 80, 80));
  });
}
