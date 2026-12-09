"""Поставити запитання агентові: підключення, контекст, запуск графа.

Два підключення з різними правами:
- роль агента (sc_agent): лише читання вітрин agent.* — нею виконується SQL, який написала модель;
- роль застосунку (sc_app): наш власний код пошуку в договорах.
"""

from __future__ import annotations

import time

import psycopg
from pydantic import BaseModel

from supplier_copilot.agent.context import load_context
from supplier_copilot.agent.graph import Answer, build_agent_graph
from supplier_copilot.config import Settings


class AgentReply(BaseModel):
    question: str
    language: str
    route: str
    answer: str
    sources: list[dict]
    sql: str | None
    rows: list[dict]
    hits: list[dict]
    grounded: bool
    unverified_numbers: list[str]
    seconds: float


def ask(question: str, settings: Settings) -> AgentReply:
    if settings.database_url_agent is None or settings.database_url_app is None:
        raise RuntimeError("База не налаштована")
    started = time.perf_counter()
    with (
        psycopg.connect(settings.database_url_agent.get_secret_value(), autocommit=True) as agent_conn,
        psycopg.connect(settings.database_url_app.get_secret_value(), autocommit=True) as app_conn,
    ):
        graph = build_agent_graph(agent_conn, app_conn, load_context(agent_conn), settings)
        state = graph.invoke({"question": question})
    answer = Answer.model_validate(state["answer"])
    return AgentReply(
        question=question,
        language=state["plan"]["language"],
        route=state["plan"]["route"],
        answer=answer.text,
        sources=[s.model_dump() for s in answer.sources],
        sql=state.get("sql"),
        rows=state.get("rows") or [],
        hits=[
            {k: h[k] for k in ("supplier_code", "contract_number", "version", "clause_no", "body")}
            for h in state.get("hits") or []
        ],
        grounded=state.get("grounded", True),
        unverified_numbers=state.get("unverified_numbers", []),
        seconds=round(time.perf_counter() - started, 1),
    )
