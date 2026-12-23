import 'dart:async';
import 'dart:io';

import 'package:camera_platform_interface/camera_platform_interface.dart';
import 'package:detail_marking_recognition/features/camera/presentation/camera_screen.dart';
import 'package:detail_marking_recognition/features/camera/presentation/photo_preview_screen.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

class CameraStub extends CameraPlatform {
  bool available = true;
  String? denied;
  String? shot;
  int opened = 0;
  bool zoomFails = false;
  final zoom = <double>[];

  @override
  Future<List<CameraDescription>> availableCameras() async {
    if (denied != null) throw CameraException(denied!, 'permission');
    return [
      if (available)
        const CameraDescription(
          name: 'front',
          lensDirection: CameraLensDirection.front,
          sensorOrientation: 90,
        ),
    ];
  }

  @override
  Future<int> createCameraWithSettings(
    CameraDescription camera,
    MediaSettings settings,
  ) async => ++opened;
  @override
  Future<void> initializeCamera(
    int id, {
    ImageFormatGroup imageFormatGroup = ImageFormatGroup.unknown,
  }) async {}
  @override
  Stream<CameraInitializedEvent> onCameraInitialized(int id) => Stream.value(
    CameraInitializedEvent(
      id,
      960,
      640,
      ExposureMode.auto,
      true,
      FocusMode.auto,
      true,
    ),
  );
  @override
  Stream<CameraErrorEvent> onCameraError(int id) =>
      StreamController<CameraErrorEvent>().stream;
  @override
  Stream<DeviceOrientationChangedEvent> onDeviceOrientationChanged() =>
      const Stream.empty();
  @override
  Future<void> lockCaptureOrientation(
    int id,
    DeviceOrientation orientation,
  ) async {}
  @override
  Future<double> getMaxZoomLevel(int id) async => 3;
  @override
  Future<double> getMinZoomLevel(int id) async => 1;
  @override
  Future<void> setZoomLevel(int id, double value) async {
    zoom.add(value);
    if (zoomFails) throw CameraException('zoom', 'zoom unavailable');
  }

  @override
  Future<void> dispose(int id) async {}
  @override
  Widget buildPreview(int id) => Text('Камера $id');
  @override
  Future<XFile> takePicture(int id) async {
    if (shot == null) throw CameraException('capture', 'capture failed');
    return XFile(shot!);
  }
}

Future<void> openCamera(WidgetTester t, CameraStub cam) async {
  final previous = CameraPlatform.instance;
  CameraPlatform.instance = cam;
  addTearDown(() => CameraPlatform.instance = previous);
  await t.pumpWidget(const MaterialApp(home: CameraScreen()));
  await t.pumpAndSettle();
}

void main() {
  testWidgets('Б74: при появлении камеры доступен повторный запуск', (t) async {
    final cam = CameraStub()..available = false;
    await openCamera(t, cam);
    expect(
      find.text('Не удалось запустить камеру. Повторите попытку.'),
      findsOneWidget,
    );
    cam.available = true;
    await t.tap(find.text('Повторить'));
    await t.pumpAndSettle();
    expect(find.text('Камера 1'), findsOneWidget);
    expect(find.text('Повторить'), findsNothing);
  });
  for (final code in [
    'CameraAccessDenied',
    'CameraAccessDeniedWithoutPrompt',
    'CameraAccessRestricted',
  ]) {
    testWidgets('Б75: отказ в доступе, $code', (t) async {
      final cam = CameraStub()..denied = code;
      await openCamera(t, cam);
      expect(
        find.text('Разрешите доступ к камере в настройках приложения.'),
        findsOneWidget,
      );
      expect(cam.opened, 0);
    });
  }
  testWidgets('Б76: восстановление камеры после сбоя съёмки', (t) async {
    final cam = CameraStub();
    await openCamera(t, cam);
    await t.tap(find.text('Снять'));
    await t.pumpAndSettle();
    expect(
      find.text('Не удалось сделать снимок. Повторите попытку.'),
      findsOneWidget,
    );
    expect(find.byType(PhotoPreviewScreen), findsNothing);
    expect(find.text('Камера 1'), findsOneWidget);
  });
  testWidgets('Б77: границы масштаба и повтор после отказа', (t) async {
    final cam = CameraStub()..zoomFails = true;
    await openCamera(t, cam);
    final controls = t.widget<GestureDetector>(
      find.byWidgetPredicate(
        (w) => w is GestureDetector && w.onScaleUpdate != null,
      ),
    );
    for (final scale in [2.0, 5.0, 0.1]) {
      controls.onScaleStart!(ScaleStartDetails());
      controls.onScaleUpdate!(ScaleUpdateDetails(scale: scale));
      await t.pump();
      cam.zoomFails = false;
    }
    expect(cam.zoom, [2, 3, 1]);
  });
  testWidgets('Б78: после сохранения снова доступна съёмка', (t) async {
    final temp = Directory.systemTemp.createTempSync('dmr_camera_');
    addTearDown(() {
      if (temp.existsSync()) temp.deleteSync(recursive: true);
    });
    final copy = File('test/fixtures/field.png')
        .copySync('${temp.path}/shot.png');
    final cam = CameraStub()..shot = copy.path;
    await openCamera(t, cam);
    await t.tap(find.text('Снять'));
    await t.pumpAndSettle();
    final preview = find.byType(PhotoPreviewScreen);
    expect(t.widget<PhotoPreviewScreen>(preview).imagePath, copy.path);
    Navigator.of(t.element(preview)).pop(true);
    await t.pumpAndSettle();
    expect(find.text('Результат успешно сохранён!'), findsOneWidget);
    expect(find.text('Камера 2'), findsOneWidget);
  });
}
