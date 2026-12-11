# Локальный запуск

Команды из корня проекта:

```sh
cp dev/.env.example dev/.env
bash dev/mocks/ldap/generate-certs.sh
docker compose --env-file dev/.env -f dev/docker-compose.yml up --build
```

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
docker compose --env-file dev/.env -f dev/docker-compose.yml up -d db ldap s3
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
своего браузера или системы. Убедитесь, что перед запуском созданы оба каталога
сертификатов: `dev/.cache/ldap` и `dev/.cache/s3`.
В консоли MinIO войдите с `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` из
`dev/.env` и один раз создайте бакет `dmr-dataset` (первый в `S3_BUCKETS`).
Приложение само не создаёт бакеты и не требует таких прав в production.
Формат `S3_BUCKETS` — имена через запятую, первый бакет используется для фото.
При обновлении старого `dev/.env` замените прежние `S3_ENDPOINT_URL`,
`S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`, `S3_BUCKET` новыми именами из примера.

Имена настроек и сроки токенов совпадают с production `.env.template`.
Для LDAP-мока используются другой порт и атрибут `uid` вместо AD `sAMAccountName`.
Создание тестового CA требует OpenSSL (в Windows можно запустить через WSL).
Существующий dev-том PostgreSQL 18 нельзя использовать с PostgreSQL 16;
для новой версии окружения нужен отдельный том или перенос данных.

API: `POST /api/auth/login` с `username` и `password`, `/api/auth/refresh`
и `/api/auth/logout` с `refresh_token`. Клиент работает по HTTP.
Токены возвращаются в JSON; access передаётся как `Authorization: Bearer ...`.

При старте backend выполняет `alembic upgrade head`, затем запускает API.
Авторизация использует настоящий `AuthRepository` и PostgreSQL из сервиса `db`.
Каждая операция получает отдельную сессию БД; транзакции фиксируются или
откатываются целиком. Подмена БД в памяти есть только в модульных тестах.
`/health` проверяет только работу процесса; доступность БД проверяется при старте,
а ошибки соединения во время запросов возвращаются как `503 DB_UNAVAILABLE`.
