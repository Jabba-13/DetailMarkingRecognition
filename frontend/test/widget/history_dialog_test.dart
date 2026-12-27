import 'dart:async';

import 'package:detail_marking_recognition/core/theme/app_theme.dart';
import 'package:detail_marking_recognition/features/auth/data/auth_api.dart';
import 'package:detail_marking_recognition/features/home/presentation/home_screen.dart';
import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import '../api_client_test.dart' show MemoryTokens, makeClient, reply;

void main() {
  Future<void> openHistory(
    WidgetTester tester,
    FutureOr<ResponseBody> Function() respond,
  ) async {
    final client = makeClient(MemoryTokens(), (request, _) {
      expect(request.uri.path, '/api/recognitions/history');
      expect(request.queryParameters, isEmpty);
      return respond();
    });
    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.light,
        home: HomeScreen(authApi: AuthApi(client: client)),
      ),
    );
    await tester.tap(find.text('История'));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 300));
  }

  Map<String, dynamic> entry(int number, String? text) => {
    'number': number,
    'created_at': DateTime(2026, 3, number, 8, 5, 9).toUtc().toIso8601String(),
    'text': text,
  };

  testWidgets('Пять последних записей, местное время и многострочный текст', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(320, 540);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final items = [
      entry(7, 'КМ.001/02\n0007'),
      entry(6, null),
      entry(5, 'АБВГД' * 15),
      entry(4, 'М-4'),
      entry(3, 'М-3'),
    ];
    await openHistory(tester, () => reply({'items': items}));
    await tester.pumpAndSettle();
    expect(find.text('07.03.2026 08:05:09'), findsOneWidget);
    expect(find.text('КМ.001/02\n0007'), findsOneWidget);
    expect(find.text('Текст не распознан'), findsOneWidget);
    final numbers = tester.widgetList<Text>(find.textContaining('№ '));
    expect(numbers.map((t) => t.data), ['№ 7', '№ 6', '№ 5', '№ 4', '№ 3']);
    await tester.ensureVisible(find.text('М-3'));
    await tester.pumpAndSettle();
    expect(find.text('М-3').hitTestable(), findsOneWidget);
    expect(find.text('Закрыть').hitTestable(), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets(
    'После сбоя можно повторить запрос и открыть обновлённую историю',
    (tester) async {
      var requests = 0;
      await openHistory(tester, () {
        requests++;
        if (requests == 1) {
          return reply({
            'error': {
              'code': 'DB_UNAVAILABLE',
              'message': 'База данных недоступна',
            },
          }, 503);
        }
        return reply({
          'items': [entry(requests, 'М-$requests')],
        });
      });
      await tester.pumpAndSettle();
      expect(find.text('База данных недоступна'), findsOneWidget);
      expect(find.textContaining('пока нет'), findsNothing);
      await tester.tap(find.text('Повторить'));
      await tester.pumpAndSettle();
      expect(find.text('М-2'), findsOneWidget);
      await tester.tap(find.text('Закрыть'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('История'));
      await tester.pumpAndSettle();
      expect(find.text('М-3'), findsOneWidget);
      expect(find.text('М-2'), findsNothing);
      expect(requests, 3);
    },
  );

  testWidgets('Окно можно закрыть, пока загружается история', (tester) async {
    final pending = Completer<ResponseBody>();
    await openHistory(tester, () => pending.future);
    expect(find.byType(CircularProgressIndicator), findsOneWidget);
    await tester.tap(find.text('Закрыть'));
    await tester.pumpAndSettle();
    pending.complete(
      reply({
        'items': [entry(1, 'М-1')],
      }),
    );
    await tester.pumpAndSettle();
    expect(find.byType(AlertDialog), findsNothing);
    expect(find.text('М-1'), findsNothing);
    expect(tester.takeException(), isNull);
  });
}
