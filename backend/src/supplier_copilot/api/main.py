"""Точка входу API.

Запуск локально (з папки backend):
    uv run uvicorn supplier_copilot.api.main:app --reload
"""

from fastapi import FastAPI, Request
from pydantic import BaseModel

from supplier_copilot.api import agent, analytics, contracts, invoices, meta
from supplier_copilot.config import get_settings

settings = get_settings()

public = settings.environment == "demo"
# Публічна версія не показує інтерактивну документацію й схему API (менше поверхні для розвідки)
app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    docs_url=None if public else "/docs",
    redoc_url=None if public else "/redoc",
    openapi_url=None if public else "/openapi.json",
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    """Захисні заголовки для всіх відповідей API."""
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"  # браузер не вгадує тип файлу
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"  # документи показуємо лише у своїй панелі
    response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
    if response.headers.get("content-type", "").startswith("application/json"):
        response.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'self'"
        response.headers["Cache-Control"] = "no-store"
    return response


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
