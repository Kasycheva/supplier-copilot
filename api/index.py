"""Точка входу для Vercel: те саме FastAPI-застосунок, що й локально (backend/src/supplier_copilot)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "src"))

from supplier_copilot.api.main import app  # noqa: E402, F401  (Vercel шукає змінну app)
