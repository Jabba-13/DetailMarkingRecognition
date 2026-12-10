ARG UV_IMAGE=ghcr.io/astral-sh/uv:0.9.11
ARG PYTHON_IMAGE=python:3.12-slim
FROM ${UV_IMAGE} AS uv
FROM ${PYTHON_IMAGE}

ARG PIP_INDEX_URL=https://pypi.org/simple
COPY --from=uv /uv /usr/local/bin/uv
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
ENV UV_NATIVE_TLS=true UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app

COPY backend/pyproject.toml backend/uv.lock ./
# Экспорт фиксирует версии и хеши, установка использует заданное зеркало.
RUN uv export --frozen --no-dev --no-emit-project --output-file /tmp/requirements.txt \
    && uv venv --python python3.12 \
    && uv pip install --python .venv/bin/python --require-hashes \
        --default-index "${PIP_INDEX_URL}" -r /tmp/requirements.txt

COPY backend/app ./app
COPY backend/alembic ./alembic
COPY backend/alembic.ini ./
COPY backend/scripts ./scripts
RUN useradd --uid 10001 --create-home appuser
USER appuser
ENV PATH="/app/.venv/bin:$PATH"
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--no-proxy-headers"]
