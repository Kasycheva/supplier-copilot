"""Точка входу API.

Запуск локально (з папки backend):
    uv run uvicorn supplier_copilot.api.main:app --reload
"""

from fastapi import FastAPI
from pydantic import BaseModel

from supplier_copilot.api import agent, analytics, contracts, invoices, meta
from supplier_copilot.config import get_settings

settings = get_settings()

app = FastAPI(title=settings.app_name, version="0.1.0")
app.include_router(invoices.router)
app.include_router(contracts.router)
app.include_router(agent.router)
app.include_router(analytics.router)
app.include_router(meta.router)


class HealthResponse(BaseModel):
    status: str
    app: str
    environment: str


@app.get("/api/health")
def health() -> HealthResponse:
    """Перевірка, що сервер працює."""
    return HealthResponse(status="ok", app=settings.app_name, environment=settings.environment)
