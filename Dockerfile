# syntax=docker/dockerfile:1
FROM python:3.14-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/code \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH"
COPY --from=ghcr.io/astral-sh/uv:0.13.12 /uv /uvx /bin/
WORKDIR /code
RUN useradd --create-home appuser

# ---------- API + worker ----------
FROM base AS backend
RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg \
 && rm -rf /var/lib/apt/lists/*
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-install-project
ARG PRELOAD_STT_MODEL=small
RUN mkdir -p /opt/models \
 && if [ -n "$PRELOAD_STT_MODEL" ]; then \
      python -c "from faster_whisper.utils import download_model; download_model('${PRELOAD_STT_MODEL}', output_dir='/opt/models/${PRELOAD_STT_MODEL}')"; \
    fi
COPY backend ./backend
RUN mkdir -p /data /models && chown appuser /data /models
ENV DATA_DIR=/data HF_HOME=/models ORT_DISABLE_TELEMETRY=1 STT_DEVICE=cpu
USER appuser
EXPOSE 8000
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000"]

# ---------- Streamlit UI ----------
FROM base AS frontend
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --only-group ui --no-install-project
COPY .streamlit ./.streamlit
COPY frontend ./frontend
USER appuser
EXPOSE 8501
CMD ["streamlit", "run", "frontend/app.py", "--server.address=0.0.0.0", "--server.port=8501"]
