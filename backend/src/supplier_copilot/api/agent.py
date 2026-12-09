"""API агента: POST /api/agent/ask {"question": "..."} → відповідь із посиланнями на джерела."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from supplier_copilot import limits
from supplier_copilot.agent.service import AgentReply, ask
from supplier_copilot.config import Settings, get_settings

router = APIRouter(prefix="/api/agent", tags=["agent"])
SettingsDep = Annotated[Settings, Depends(get_settings)]


class Question(BaseModel):
    question: str = Field(min_length=3, max_length=500)


def _client_ip(request: Request) -> str:
    # За проксі (Vercel) справжня адреса — перша в X-Forwarded-For
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


@router.post("/ask")
def ask_agent(body: Question, request: Request, settings: SettingsDep) -> AgentReply:
    allowed, _remaining = limits.take(limits.client_key(_client_ip(request), settings), settings)
    if not allowed:
        raise HTTPException(429, "Ліміт запитань на годину вичерпано. Спробуйте пізніше.")
    try:
        return ask(body.question, settings)
    except Exception as e:
        if "RESOURCE_EXHAUSTED" in str(e) or "429" in str(e):
            raise HTTPException(
                503, "Модель тимчасово недоступна (ліміт безкоштовного тарифу). Спробуйте пізніше."
            ) from e
        raise
