# Python 3.12 соответствует pyproject.toml и переданным ML-моделям.
ARG BACKEND_BASE_IMAGE=gitflic.pzm.su/python:3.12-slim
FROM ${BACKEND_BASE_IMAGE}

ARG PYPI_INDEX_URL=https://pypi-mirror.gitverse.ru/simple/

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    YOLO_OFFLINE=true \
    YOLO_AUTOINSTALL=false \
    YOLO_CONFIG_DIR=/app/data/ultralytics \
    OMP_NUM_THREADS=1 \
    MKL_NUM_THREADS=1 \
    OPENBLAS_NUM_THREADS=1 \
    NUMEXPR_NUM_THREADS=1

WORKDIR /app

# Ultralytics и PaddleX требуют обычные сборки OpenCV из своих зависимостей.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 libgomp1 \
    && rm -rf /var/lib/apt/lists/*

# Зависимости устанавливаются до копирования кода приложения.
COPY backend/requirements.txt backend/constraints.txt ./

# Пакеты устанавливаются из заданного индекса с ограничениями версий.
RUN unset PIP_INDEX_URL PIP_EXTRA_INDEX_URL PIP_FIND_LINKS \
    && export PIP_CONFIG_FILE=/dev/null PIP_INDEX_URL="$PYPI_INDEX_URL" \
    && python -m pip install \
        --no-cache-dir \
        --only-binary=:all: \
        --timeout 300 \
        -r requirements.txt \
        -c constraints.txt \
    && python -m pip check \
    && python -c "import fastapi, sqlalchemy, psycopg, ldap3, cv2, torch, paddle; from paddleocr import TextRecognition; from ultralytics import YOLO; print('Backend and ML dependencies OK')"

# Код приложения и миграции.
COPY backend/app ./app
COPY backend/alembic ./alembic
COPY backend/alembic.ini ./
COPY backend/scripts ./scripts

RUN mkdir -p /app/data \
    && useradd --uid 10001 --create-home appuser \
    && chown appuser:appuser /app/data
USER appuser

EXPOSE 8000

# При ошибке миграций API не запускается; exec передаёт ему сигналы Docker.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1 --no-proxy-headers"]
