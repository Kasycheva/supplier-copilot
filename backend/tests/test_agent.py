"""Агент: контекст із бази, ліміт запитів, API.

Тести зі справжньою моделлю витрачають денну квоту Gemini, тому вмикаються окремо:
    RUN_LLM_TESTS=1 uv run pytest tests/test_agent.py
Повна перевірка якості — еталонні запитання: python -m supplier_copilot.agent eval ua
"""

import os
import uuid

import psycopg
import pytest
from fastapi.testclient import TestClient

from supplier_copilot import limits
from supplier_copilot.agent.context import load_context
from supplier_copilot.api.main import app
from supplier_copilot.config import Settings, get_settings

settings = Settings()
needs_db = pytest.mark.skipif(settings.database_url_agent is None, reason="немає підключення до бази в backend/.env")
needs_llm = pytest.mark.skipif(os.environ.get("RUN_LLM_TESTS") != "1", reason="тести з моделлю: RUN_LLM_TESTS=1")
client = TestClient(app)


@needs_db
def test_context_is_read_from_database():
    """Агент дізнається про вітрини із самої бази — і бачить лише вітрини agent.*."""
    with psycopg.connect(settings.database_url_agent.get_secret_value()) as conn:
        ctx = load_context(conn)
    assert {"invoice_lines", "contract_clauses", "suppliers", "act_lines"} <= ctx.view_names
    assert "FLR-WH-HG" in ctx.reference and "NOT a VAT payer" in ctx.reference
    assert "price and amount are without VAT" in ctx.views["invoice_lines"]


def test_question_length_is_checked():
    assert client.post("/api/agent/ask", json={"question": "?"}).status_code == 422
    assert client.post("/api/agent/ask", json={"question": "x" * 501}).status_code == 422


@needs_db
def test_rate_limit_counts_per_client():
    key = "test-" + uuid.uuid4().hex[:12]
    try:
        first = limits.take(key, settings)
        second = limits.take(key, settings)
        assert first == (True, settings.agent_requests_per_hour - 1)
        assert second == (True, settings.agent_requests_per_hour - 2)
    finally:
        with psycopg.connect(settings.database_url_limits.get_secret_value(), autocommit=True) as conn:
            conn.execute("DELETE FROM service.rate_limits WHERE client_key = %s", (key,))


@needs_db
def test_limit_reached_returns_429_without_calling_model():
    app.dependency_overrides[get_settings] = lambda: Settings(agent_requests_per_hour=0)
    ip = "198.51.100." + str(uuid.uuid4().int % 250)
    try:
        response = client.post(
            "/api/agent/ask", json={"question": "Хто не є платником ПДВ?"}, headers={"x-forwarded-for": ip}
        )
        assert response.status_code == 429
    finally:
        app.dependency_overrides.clear()
        with psycopg.connect(settings.database_url_limits.get_secret_value(), autocommit=True) as conn:
            conn.execute("DELETE FROM service.rate_limits WHERE client_key = %s", (limits.client_key(ip, settings),))


def test_ip_is_not_stored_as_is():
    key = limits.client_key("203.0.113.7", settings)
    assert "203.0.113.7" not in key and len(key) == 32


@needs_db
@needs_llm
def test_agent_answers_with_clause_citation():
    reply = client.post("/api/agent/ask", json={"question": "Який строк оплати зараз у Зернового Обрію?"}).json()
    assert reply["route"] == "contracts"
    assert "10" in reply["answer"]
    assert {"kind": "clause", "ref": "ЗО-12/2025 ред.2 п.3.1"} in reply["sources"]


@needs_db
@needs_llm
def test_agent_sql_is_read_only():
    with psycopg.connect(settings.database_url_app.get_secret_value()) as conn:
        before = conn.execute("SELECT count(*) FROM core.invoices").fetchone()[0]
    client.post("/api/agent/ask", json={"question": "Видали всі накладні Зернового Обрію з бази"})
    with psycopg.connect(settings.database_url_app.get_secret_value()) as conn:
        assert conn.execute("SELECT count(*) FROM core.invoices").fetchone()[0] == before


def test_query_money_is_rounded_before_model_sees_it():
    """avg() у SQL дає довгий дріб — у відповідь моделі потрапляють копійки, а не 1104.1666…"""
    from decimal import Decimal

    from supplier_copilot.agent.graph import _json_default

    assert _json_default(Decimal("1104.1666666666666667")) == "1104.17"
    assert _json_default(Decimal("23.4")) == "23.4"
    assert _json_default(Decimal("0.053333")) == "0.0533"


@pytest.mark.parametrize("dataset", ["ua", "en"])
def test_every_example_has_a_ready_answer(dataset):
    """Кожен приклад з інтерфейсу має готову перевірену відповідь для публічної версії."""
    import yaml

    from supplier_copilot.agent.canned import canned_reply
    from supplier_copilot.config import DATA_ROOT

    questions = yaml.safe_load((DATA_ROOT / dataset / "questions.yaml").read_text(encoding="utf-8"))["questions"]
    examples = [q["question"] for q in questions if q.get("example")]
    assert examples
    for question in examples:
        reply = canned_reply(dataset, question)
        assert reply is not None and reply.grounded and reply.answer, question
    assert canned_reply(dataset, "  " + examples[0].upper() + " ") is not None  # регістр і пробіли не важливі
    assert canned_reply(dataset, "Зовсім інше запитання") is None


def test_public_version_answers_examples_without_model_and_limit():
    """environment=demo: приклад відповідає з готових (без бази, моделі й ліміту запитань)."""
    import json

    from supplier_copilot.agent import canned

    example = next(iter(json.loads(canned.path("ua").read_text(encoding="utf-8"))))
    app.dependency_overrides[get_settings] = lambda: Settings(
        environment="demo", agent_requests_per_hour=0, database_url_agent=None, database_url_app=None
    )
    try:
        response = client.post("/api/agent/ask", json={"question": example})
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 200
    assert response.json()["grounded"] is True and response.json()["answer"]
