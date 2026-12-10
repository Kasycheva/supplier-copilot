"""API агента: POST /api/agent/ask {"question": "..."} → відповідь із посиланнями на джерела."""

from __future__ import annotations

import yaml
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from supplier_copilot import limits
from supplier_copilot.agent.canned import canned_reply
from supplier_copilot.agent.service import AgentReply, ask
from supplier_copilot.api.deps import ScopeDep
from supplier_copilot.config import DATA_ROOT
from supplier_copilot.scope import DatabaseNotConfigured

router = APIRouter(prefix="/api/agent", tags=["agent"])


class Question(BaseModel):
    question: str = Field(min_length=3, max_length=500)


@router.get("/examples")
def examples(scope: ScopeDep) -> list[str]:
    """Приклади запитань для інтерфейсу: з еталонних запитань набору (на них перевірено правильність відповідей)."""
    path = DATA_ROOT / scope.dataset / "questions.yaml"
    questions = yaml.safe_load(path.read_text(encoding="utf-8"))["questions"]
    return [q["question"] for q in questions if q.get("example")]


def _client_ip(request: Request) -> str:
    # За проксі (Vercel) справжня адреса — перша в X-Forwarded-For
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


@router.post("/ask")
def ask_agent(body: Question, request: Request, scope: ScopeDep) -> AgentReply:
    settings = scope.settings
    # Публічна версія: приклад із інтерфейсу отримує готову перевірену відповідь без виклику моделі й без ліміту
    if settings.environment == "demo" and (ready := canned_reply(scope.dataset, body.question)):
        return ready
    allowed, _remaining = limits.take(limits.client_key(_client_ip(request), settings), settings)
    if not allowed:
        raise HTTPException(429, "Ліміт запитань на годину вичерпано. Спробуйте пізніше.")
    try:
        return ask(body.question, scope)
    except DatabaseNotConfigured as e:
        raise HTTPException(503, "База не налаштована") from e
    except Exception as e:
        if "RESOURCE_EXHAUSTED" in str(e) or "429" in str(e):
            raise HTTPException(
                503, "Модель тимчасово недоступна (ліміт безкоштовного тарифу). Спробуйте пізніше."
            ) from e
        raise
