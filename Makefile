.PHONY: dev infra api worker worker-gpu gpu-check stt stt-gpu frontend up down test test-backend test-frontend test-slow lint fmt openapi

CELERY = celery -A backend.worker.celery_app:celery_app worker --loglevel=INFO --concurrency=1
GPU_LIBS = $(shell uv run --group gpu python -c "import site,glob;print(':'.join(glob.glob(site.getsitepackages()[0]+'/nvidia/*/lib')))")

dev:        ; docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build
infra:      ; docker compose up -d postgres redis
api:        ; uv run uvicorn backend.main:app --reload
worker:     ; uv run $(CELERY)
worker-gpu: ; LD_LIBRARY_PATH=$(GPU_LIBS) uv run --group gpu $(CELERY)
gpu-check:  ; LD_LIBRARY_PATH=$(GPU_LIBS) uv run --group gpu python -c "import ctranslate2 as c; print('GPUs:', c.get_cuda_device_count(), c.get_supported_compute_types('cuda'))"
stt:        ; uv run python -m backend.engines $(FILE)
stt-gpu:    ; LD_LIBRARY_PATH=$(GPU_LIBS) uv run --group gpu python -m backend.engines $(FILE)
frontend:   ; API_URL=http://localhost:8000 uv run --group ui streamlit run frontend/app.py
up:         ; docker compose up --build
down:       ; docker compose down
test:          test-backend test-frontend
test-backend:  ; uv run pytest -q tests/backend
test-frontend: ; uv run --group ui pytest -q tests/frontend
test-slow:     ; uv run pytest -q -m slow tests/backend/integration
lint:       ; uv run ruff check . && uv run ruff format --check .
fmt:        ; uv run ruff check --fix . && uv run ruff format .
openapi:    ; uv run python -c "import json; from backend.main import app; print(json.dumps(app.openapi(), indent=2))" > docs/openapi.json
