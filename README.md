# Detail Marking Recognition

Flutter-приложение для Android и FastAPI-сервер распознавания маркировки.
Реализован контур авторизации; модули распознавания и слой БД находятся в разработке.

- `frontend/` — экраны, форма полей и редактор полигонов.
- `backend/` — API, сервисы, CV/OCR, PostgreSQL и S3.
- `dev/` — локальный запуск на CPU и моки.

Локальный запуск: [dev/README.md](dev/README.md).

Backend без Docker:

```sh
cd backend
uv sync --locked
uv run uvicorn app.main:app --reload
```


Для развёртывания используются `docker-compose.yml`, `backend/Dockerfile` и `.env.template`.
Production `.env.template` задаёт имена настроек и значения по умолчанию;
dev использует те же имена. Backend читает настройки через `app/core/config.py`.
В Python значений по умолчанию нет: все параметры обязательны и приходят
из `.env` или переменных окружения GitFlic. Пропущенный параметр останавливает запуск.
В `ALLOWED_NETWORKS` задаются разрешённые клиентские CIDR через запятую.
`SECRET_KEY` должен содержать не менее 32 символов. Клиент использует HTTP,
проверка корпоративного пароля выполняется по LDAPS с CA из `LDAP_CA_CERT`.

API авторизации: `/api/auth/login`, `/api/auth/refresh`, `/api/auth/logout`.
Запрос проходит через роут → сервис → репозиторий → PostgreSQL.
LDAPS и сценарии входа, обновления и выхода находятся в `app/services/auth.py`;
подпись JWT и проверка токенов — в `app/core/security.py`.
Access передаётся в заголовке `Authorization: Bearer ...`, refresh — в JSON.
При обновлении старый refresh отзывается, а новый сохраняет тот же `session_id`.
Повторный выход успешен. Уже выданный access действует до своего `exp`.
Ошибки имеют вид `{"error":{"code":"...","message":"...","details":[]}}`.
Для защищённых методов используется `Depends(current_user)` из `app/api/dependencies.py`;
эта зависимость проверяет сеть и токен. Для auth-маршрутов проверяется только сеть.

Разработчик БД реализует контракт `app/repositories/auth.py` и подключает адаптер
через `create_app(repository=...)` в `app/main.py`. Модели и SQL здесь не реализованы.
До подключения репозитория login/refresh возвращают `503 DB_UNAVAILABLE`.
Ротация и выход сериализуются по `session_id` в одной транзакции репозитория.
Лимит входа (3 неверных пароля, блокировка на 10 минут) хранится в процессе:
текущий production запускает один worker; после перезапуска счётчик сбрасывается.
Для нескольких процессов/реплик потребуется общий backend счётчика.
