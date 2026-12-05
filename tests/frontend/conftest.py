"""Setup for frontend tests.

The web app is a separate client of the HTTP API, so these tests never import `backend`.
They import the app's modules the way Streamlit does when it runs `frontend/app.py`
(`import api_client`, `import transcript_player`), which is why `frontend/` is put on the
import path here. If the frontend is replaced, this folder is replaced with it.

Streamlit lives in the `ui` dependency group: run with `make test-frontend`
(or `uv run --group ui pytest tests/frontend`).
"""

import sys
from pathlib import Path

FRONTEND_DIR = Path(__file__).resolve().parents[2] / "frontend"

if str(FRONTEND_DIR) not in sys.path:
    sys.path.insert(0, str(FRONTEND_DIR))
