# Локальный запуск

Команды из корня проекта:

```powershell
Copy-Item dev/.env.example dev/.env
docker compose --env-file dev/.env -f dev/docker-compose.yml up --build
```

- Backend: http://localhost:28000/docs
- PostgreSQL: localhost:25432
- LDAP-мок: localhost:21389
- S3: http://localhost:29000
- Консоль S3: http://localhost:29001

Режим распознавания — CPU. Моки находятся в `dev/mocks/`.
