# Detail Marking Recognition — Frontend

Flutter-приложение для распознавания маркировки на деталях.

## Запуск

Mock-режим (без бэкенда):
    flutter pub get
    flutter run
    → на экране входа «Войти в тестовом режиме (mock)»

С реальным бэкендом:
    flutter run --dart-define=API_BASE_URL=http://<IP>:8000

Release:
    flutter build apk --release --dart-define=API_BASE_URL=http://<IP>:8000

## Стек
Flutter, dio, camera, flutter_secure_storage, flutter_image_compress,
material_ui, шрифт Rosatom (assets/fonts/).

## Тема
Фирменный стиль Росатом: `lib/core/theme/` (app_colors, app_text_styles, app_theme).
Цвета: #003274 (primary), #ECF0F1 (background), #24364B (text).
Типографика: h1 27/400, h2 19/400, body 15/400. Скругления 5px/7px.

## Известные ограничения
- Добавление поля: готовая bounding-рамка, не ручная расстановка вершин.
- Ориентация: только portraitUp.
- HTTP (usesCleartextTraffic=true). При переходе на HTTPS — убрать флаг.
- Mock активен только в kDebugMode + mock_ токен, в release невидим.