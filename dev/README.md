# Локальный запуск

Команды из корня проекта:

```powershell
Copy-Item dev/.env.example dev/.env
bash dev/mocks/ldap/generate-certs.sh
docker compose --env-file dev/.env -f dev/docker-compose.yml up --build
```

- Backend: http://localhost:28000/docs
- PostgreSQL: localhost:25432
- LDAPS-мок: localhost:21389 (CA: `dev/.cache/ldap/ca.crt`)
- S3: http://localhost:29000
- Консоль S3: http://localhost:29001

Режим распознавания — CPU. Моки находятся в `dev/mocks/`.

Имена настроек и сроки токенов совпадают с production `.env.template`.
Для LDAP-мока используются другой порт и атрибут `uid` вместо AD `sAMAccountName`.
Создание тестового CA требует OpenSSL (в Windows можно запустить через WSL).
Существующий dev-том PostgreSQL 18 нельзя использовать с PostgreSQL 16;
для новой версии окружения нужен отдельный том или перенос данных.

API: `POST /api/auth/login` с `username` и `password`, `/api/auth/refresh`
и `/api/auth/logout` с `refresh_token`. Клиент работает по HTTP.
Токены возвращаются в JSON; access передаётся как `Authorization: Bearer ...`.

Реализация БД подключается через `create_app(repository=...)` в `app/main.py`.
Без неё вход и обновление возвращают `503 DB_UNAVAILABLE`; подмены БД в памяти
в рабочем приложении нет. `/health` проверяет только работу процесса.
Контракт интеграции описан в `backend/app/repositories/auth.py`.
