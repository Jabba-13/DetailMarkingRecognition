# Detail Marking Recognition

Flutter-приложение для Android и FastAPI-сервер распознавания маркировки.
Подготовлена структура проекта, прикладные модули пока без реализации.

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
Значения окружения задаются отдельно. В `gitflic-ci.yaml` пока только этапы CI без jobs.
