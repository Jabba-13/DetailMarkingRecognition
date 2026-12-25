# Detail Marking Recognition

Android-приложение на Flutter и сервер FastAPI для распознавания маркировки деталей.
Пользователь входит через AD, фотографирует одну маркировку, проверяет распознанные
поля и подтверждает результат. Сервер сохраняет фотографию в S3, а исходные
и исправленные поля — в PostgreSQL. Подтверждённые образцы можно выгрузить за период.

## Структура

- `frontend/` — Android-приложение: вход, главная страница, камера, предпросмотр, форма и редактор полигонов.
- `backend/app/` — API, авторизация, CV/OCR, репозитории и клиент S3.
- `backend/alembic/` — миграции PostgreSQL.
- `backend/scripts/export_dataset.py` — сборка датасета через API или командную строку.
- `dev/` — локальное окружение с PostgreSQL, LDAP и MinIO.
- `dop_info/trained_models/` — переданный комплект моделей; нужен для запуска распознавания.

## Локальный запуск

Полная инструкция: [dev/README.md](dev/README.md). Команды из корня проекта:

```sh
docker compose --env-file dev/.env.example -f dev/docker-compose.yml up -d --build
```

При первом запуске Compose создаёт сертификаты LDAP и MinIO, а MinIO создаёт
бакеты из `S3_BUCKETS`. Для своих настроек скопируйте `dev/.env.example` в
`dev/.env` и укажите этот файл в параметре `--env-file`.

- Swagger: http://localhost:28000/docs
- Выгрузка датасета: http://localhost:28000/api/export_dataset
- Консоль MinIO: https://localhost:29001
- PostgreSQL: `localhost:25432`

Для MinIO используется CA из `dev/.cache/ldap/ca.crt`.
Backend при старте применяет миграции, проверяет БД, загружает и прогревает модели.
Без весов или при ошибке их загрузки API не запускается.

### Android

Нужны Flutter 3.32.8 (Dart 3.8.1), Android SDK 35, NDK 28.2.13676358 и JDK 17 или 21.
Поддерживаются устройства с Android 6.0 (API 23) и новее.
Flutter закреплён для поддержки Android 6; выбор SDK описан в [frontend/README.md](frontend/README.md).

```sh
cd frontend
flutter pub get
flutter run --dart-define=API_BASE_URL=http://10.0.2.2:28000/api
```

`10.0.2.2` — адрес компьютера из стандартного Android Emulator.
На телефоне укажите IP компьютера в локальной сети. В dev для доступа с телефона
предусмотрен `DEV_BACKEND_BIND=0.0.0.0`.

Сборка APK:

```sh
flutter build apk --release --dart-define=API_BASE_URL=http://SERVER_IP:28000/api
```

Результат: `frontend/build/app/outputs/flutter-apk/app-release.apk`.
Порт production берётся из `BACKEND_PORT`. Сейчас release использует debug-ключ;
для постоянного распространения настройте корпоративную подпись.
Подробности: [frontend/README.md](frontend/README.md).

### Backend без Docker

Нужны Python 3.12, PostgreSQL, доступ к LDAPS и S3, сертификаты CA и локальные веса.

```sh
cd backend
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt -c constraints.txt
alembic upgrade head
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

Перед запуском задайте все настройки в `backend/.env` или окружении.
Используйте обычные присваивания `ИМЯ=значение` с уже подставленными путями и секретами.
`DATABASE_URL` использует драйвер `postgresql+psycopg`.
Для внутреннего зеркала пакетов задайте `PIP_INDEX_URL`.

## Настройки и развёртывание

Production-настройки описаны в [.env.template](.env.template).
В Python нет значений по умолчанию: каждый параметр обязателен.
Dev использует те же имена настроек с локальными значениями.
Не сохраняйте заполненные `.env` и ключи доступа в Git.

Dockerfile устанавливает зависимости через pip:
`backend/requirements.txt` содержит прямые зависимости,
`backend/constraints.txt` — ограничения версий.
Базовый образ задаётся через `BACKEND_BASE_IMAGE`, зеркало пакетов — `PYPI_INDEX_URL`.

В production [docker-compose.yml](docker-compose.yml) запускает PostgreSQL и backend.
Android-приложение устанавливается из APK; отдельного контейнера frontend нет.
GitFlic собирает и публикует образ backend, развёртывание запускается вручную.
Для Compose нужна внешняя сеть `dmr`; production backend использует настроенный GPU.

Веса и сертификаты монтируются только для чтения:

- `MODEL_PATH_YOLO` → `WEIGHTS_PATH_YOLO`: файл YOLO `best.pt`.
- `MODEL_PATH_PADDLE` → `WEIGHTS_PATH_PADDLE`: каталог с
  `inference.json`, `inference.pdiparams` и `inference.yml`.
- `AUTH_CA_PATH` → `LDAP_CA_CERT`: CA для подключения к AD по LDAPS.
- `SSL_CERT_FILE`: CA или цепочка CA для S3, по одинаковому абсолютному пути на хосте и в контейнере.

Список `S3_BUCKETS` задаётся через запятую:
`products-marks-uploads,products-marks-backups`.
Фотографии записываются в первый бакет; резервные бакеты автоматически не заполняются.
S3-клиент использует `S3_ENDPOINT` (HTTPS), `S3_REGION`,
`AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` и проверяет сертификат через `SSL_CERT_FILE`.

## API и авторизация

| Метод | Путь | Назначение |
| --- | --- | --- |
| POST | /api/auth/login | Вход по username, password и device_id |
| POST | /api/auth/refresh | Ротация пары токенов по refresh_token |
| POST | /api/auth/logout | Отзыв сессии по refresh_token |
| GET | /api/field-classes | Справочник классов и unknown_class_id |
| POST | /api/recognitions | Распознавание JPEG/PNG, multipart-поле photo |
| POST | /api/recognitions/{UUID}/confirm | Сохранение подтверждённых полей |
| GET | /api/export_dataset | Страница входа и выбора дат |
| POST | /api/export_dataset | Скачивание ZIP по date_from и date_to |
| GET | /health | Проверка работы процесса |

Распознавание, справочник, подтверждение и скачивание ZIP требуют
`Authorization: Bearer <access_token>`. Полные схемы находятся в Swagger.

Access — JWT, refresh — случайная строка; в БД хранится только хеш refresh.
При обновлении старый refresh отзывается, новая пара относится к той же сессии.
Выход отзывает сессию; уже выданный access действует до своего срока истечения.
Проверка пароля выполняется в AD по LDAPS. Ролей администратора и подтверждения почты нет.

Flutter хранит пару токенов в Secure Storage и восстанавливает сессию при запуске.
На истёкший access выполняется один общий refresh для параллельных запросов.
Запрос повторяется с новым Bearer; для фото создаётся новый multipart.
Сбой сети сохраняет токены для повтора, недействительный refresh возвращает на вход.
Ограничение попыток входа задаётся сервером по `device_id`, а не по логину или IP.
Приложение создаёт постоянный случайный идентификатор установки и хранит его
в Secure Storage после выхода из аккаунта. Страница экспорта хранит свой ID
в `localStorage`. Три неверные попытки с разными логинами на одном устройстве
тоже включают блокировку на 10 минут. Клиент показывает ошибку и `Retry-After`.
Счётчик хранится в памяти backend и сбрасывается при перезапуске сервера.
Очистка данных клиента позволяет получить новый ID; аппаратная проверка устройства
не используется. Формат `device_id` описан в [контракте API](frontend/API_CONTRACT.md).

Ошибки API имеют общий формат:

```json
{"error": {"code": "...", "message": "...", "details": []}}
```

## Распознавание и сохранение

Используются YOLO11n OBB v18 и `cyrillic_PP-OCRv5_mobile_rec` v12 из переданного
комплекта. Загрузка моделей из Интернета при запуске отключена.
Снимок проходит цепочку: YOLO → вырезки повёрнутых областей → OCR.

Координаты относятся к изображению после EXIF-поворота.
Классы берутся из PostgreSQL, их ID не зашиты в клиент.
Нечитаемая строка возвращается как `suggested_text: null`.
В кадре должна быть одна маркировка; неоднозначность поворота текста на 180° остаётся.

До подтверждения исходное фото и поля находятся в памяти одного worker с ограничением
по времени, числу результатов и объёму. После перезапуска они теряются.
Клиент отправляет полный список `verified_fields`; сервер проверяет текст, классы
и геометрию полигонов. Первый успех возвращает 201, одинаковый повтор — 200,
изменение уже сохранённого результата — 409.

Фото записывается в S3, затем оба набора полей фиксируются одной транзакцией БД.
При сбое возможен повтор с тем же UUID. У S3 и PostgreSQL нет общей транзакции:
незавершённое сохранение может оставить объект, который требует сверки с БД.
Автоматического удаления таких объектов нет.

## Выгрузка датасета

Откройте `/api/export_dataset`, войдите через AD и выберите начальную и конечную дату.
Обе даты включаются; период считается по `marking_photo.created_at` в `EXPORT_TIMEZONE`.
Любой вошедший пользователь выгружает все подтверждённые образцы периода.

ZIP содержит `images/<UUID>.jpg|png`, `annotations/<UUID>.json`,
`field_classes.json` и `dataset.json`. Аннотации включают исходные и подтверждённые поля.
Фото не перекодируются; при обучении учитывайте EXIF-поворот.
Разбиение train/val/test и конвертация в формат обучения выполняются отдельно.

Сборщик проверяет SHA-256 и лимиты `EXPORT_MAX_SAMPLES`/`EXPORT_MAX_BYTES`.
Ошибка чтения фотографии прерывает выгрузку целиком. Временный ZIP удаляется
после скачивания или ошибки; принудительное завершение процесса может оставить его в `DATA_DIR`.

Тот же сборщик работает без загрузки ML-моделей:

```sh
cd backend
python -m scripts.export_dataset --date-from 2026-12-01 --date-to 2026-12-11 --output dataset.zip
```

## Проверки и ограничения

```sh
cd frontend
flutter analyze
flutter test
```

Для backend установите инструменты в активированное окружение:

```sh
cd backend
python -m pip install 'pytest>=8.0,<10.0' 'httpx>=0.27,<1.0' 'ruff>=0.8,<1.0' -c constraints.txt
python -m pytest -q
```

Интеграционным тестам нужна отдельная PostgreSQL с применёнными миграциями
и `TEST_DATABASE_URL`. Они создают тестовые записи; рабочую БД использовать нельзя.
Без этой переменной проверки PostgreSQL пропускаются.

Backend запускается одним worker: временные результаты, очередь моделей и счётчик
попыток входа хранятся в процессе. Для нескольких реплик потребуются общие хранилища.
Срок в 5 секунд из спецификации нужно проверить на рабочем сервере.
Версии основных ML-библиотек закреплены, но полное совместное окружение
PyTorch/Paddle и реальный инференс ещё требуют проверки; constraints не фиксирует
все транзитивные ML-зависимости.
