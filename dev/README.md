# Локальный запуск

Для запуска сервера на Linux x86-64 нужен Docker с Compose и интернет для первой
сборки. В Windows используйте Docker Desktop в режиме Linux-контейнеров.
Из корня свежего клона выполните одну команду.

```sh
docker compose --env-file dev/.env.example -f dev/docker-compose.yml up -d --build
```

Compose запускает сервис `certs` со встроенным OpenSSL перед LDAP и MinIO.
Он создаёт локальный CA и сертификаты в `dev/.cache/` и повторно использует их
при перезапуске. Backend получает публичный сертификат CA в `/certs/ca.crt`.
Для своих портов или путей скопируйте `dev/.env.example` в `dev/.env` и укажите
его в параметре `--env-file`.

- Backend: http://localhost:28000/docs
- PostgreSQL: localhost:25432
- LDAPS-мок: localhost:21389 (CA: `dev/.cache/ldap/ca.crt`)
- S3: https://localhost:29000
- Консоль S3: https://localhost:29001
- Выгрузка датасета: http://localhost:28000/api/export_dataset

Android запускается отдельно: см. [frontend/README.md](../frontend/README.md).
Для эмулятора базовый адрес API — `http://10.0.2.2:28000/api`.
Для телефона укажите IP компьютера в локальной сети.
`DEV_BACKEND_BIND=0.0.0.0` в примере открывает dev API для подключения с телефона;
для запуска только на компьютере можно указать `127.0.0.1`.

Режим распознавания — CPU. Моки находятся в `dev/mocks/`.
Локальный S3 использует архивный образ MinIO от Bitnami с закреплённым digest.

## Backend из локального окружения Python

PostgreSQL, LDAP и S3 можно оставить в Docker, а API запустить из `.venv`:

```sh
docker compose --env-file dev/.env.example -f dev/docker-compose.yml up -d db ldap s3
cd backend
.venv/bin/python -m alembic upgrade head
.venv/bin/python -m uvicorn app.main:app --env-file .env --host 127.0.0.1 --port 28000
```

Перед запуском подготовьте `backend/.env` с локальными настройками:
БД — `127.0.0.1:25432`, LDAP — `localhost:21389`, S3 — `https://localhost:29000`.
Пути к моделям, `DATA_DIR`, `LDAP_CA_CERT` и `SSL_CERT_FILE` должны указывать
на файлы компьютера. Параметры `/app/...` и имена `db`, `ldap`, `s3` предназначены
для backend внутри Docker. Для проверки на подключённом телефоне используйте
[подключение через USB](../frontend/README.md).

Для первого создания `.venv` используйте инструкцию backend без Docker
в корневом README. Если нужен только CPU, установите PyTorch до остальных пакетов:

```sh
python -m pip install --no-deps --index-url https://download.pytorch.org/whl/cpu torch==2.6.0 torchvision==0.21.0
python -m pip install -r requirements.txt -c constraints.txt
```

## Модели и сертификаты

Пути `MODEL_PATH_YOLO` и `MODEL_PATH_PADDLE` в примере указывают на переданный
комплект `dop_info/trained_models`. Файл YOLO и каталог OCR целиком монтируются
только для чтения в `WEIGHTS_PATH_YOLO` и `WEIGHTS_PATH_PADDLE` внутри контейнера.
Если комплект лежит в другом месте, задайте его пути в `dev/.env`.
Без весов backend останавливается при старте. Автоматических скачиваний нет.
Добавьте в существующий `dev/.env` параметры инференса из `dev/.env.example`.
Сборка устанавливает пакеты через pip из `backend/requirements.txt`
с ограничениями `backend/constraints.txt`. Ограничения моделей и проверки
совместимости ML-окружения описаны в корневом README.

Скрипт сертификатов создаёт общий dev CA и отдельные сертификаты LDAP/MinIO.
Backend доверяет CA через `LDAP_CA_CERT` и `SSL_CERT_FILE`.
Для открытия консоли MinIO добавьте `dev/.cache/ldap/ca.crt` в доверенные CA
своего браузера или системы. Локальный MinIO при запуске создаёт бакеты из
`S3_BUCKETS`. По умолчанию фото сохраняются в первый бакет `dmr-dataset`.
Для входа в консоль используйте `AWS_ACCESS_KEY_ID` и `AWS_SECRET_ACCESS_KEY`
из выбранного env-файла.
При обновлении старого `dev/.env` замените прежние `S3_ENDPOINT_URL`,
`S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`, `S3_BUCKET` новыми именами из примера.

Имена настроек и сроки токенов совпадают с production `.env.template`.
Для LDAP-мока используются другой порт и атрибут `uid` вместо AD `sAMAccountName`.
Существующий dev-том PostgreSQL 18 нельзя использовать с PostgreSQL 16;
для новой версии окружения нужен отдельный том или перенос данных.

API: `POST /api/auth/login` с `username`, `password` и `device_id`, `/api/auth/refresh`
и `/api/auth/logout` с `refresh_token`. Клиент работает по HTTP.
Токены возвращаются в JSON; access передаётся как `Authorization: Bearer ...`.

При старте backend выполняет `alembic upgrade head`, затем запускает API.
Авторизация использует настоящий `AuthRepository` и PostgreSQL из сервиса `db`.
Каждая операция получает отдельную сессию БД; транзакции фиксируются или
откатываются целиком. Подмена БД в памяти есть только в модульных тестах.
`/health` проверяет только работу процесса; доступность БД проверяется при старте,
а ошибки соединения во время запросов возвращаются как `503 DB_UNAVAILABLE`.
