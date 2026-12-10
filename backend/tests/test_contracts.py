"""Договори: розпізнавання за пунктами, захист від вигадок моделі, порівняння, пошук за змістом, API."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from supplier_copilot.api.main import app
from supplier_copilot.config import DATA_ROOT, Settings, get_settings
from supplier_copilot.contracts.compare import Change, _numbers, verify_changes
from supplier_copilot.contracts.extract import extract_contract
from supplier_copilot.datagen.contracts import build_contract
from supplier_copilot.datagen.loader import load_dataset
from supplier_copilot.lang import get_lang

settings = Settings()
needs_db = pytest.mark.skipif(settings.database_url_app is None, reason="немає підключення до бази в backend/.env")
needs_llm = pytest.mark.skipif(settings.google_api_key is None, reason="немає ключа Gemini в backend/.env")
CONTRACTS = DATA_ROOT / "ua" / "generated" / "contracts"
client = TestClient(app)


@pytest.mark.parametrize("path", sorted(CONTRACTS.glob("*.pdf")), ids=lambda p: p.stem)
def test_contract_is_read_clause_by_clause(path: Path):
    ds = load_dataset(DATA_ROOT / "ua")
    code, version = path.stem.split("-")[0], int(path.stem[-1])
    reference = build_contract(ds, ds.supplier(code), version)
    doc = extract_contract(path.read_bytes(), get_lang("uk"))
    assert [(c.clause_no, c.body) for c in doc.clauses] == [
        (cl.number, cl.text) for s in reference.sections for cl in s.clauses
    ]
    assert [(r.name, r.price) for r in doc.spec] == [(r.name, r.price) for r in reference.spec]
    assert doc.prices_include_vat == reference.terms.prices_include_vat


def test_numbers_are_normalized():
    assert _numbers("від 10 000,00 грн за 14 днів") == {"10000", "14"}
    assert _numbers("з 10 до 100, ставка 20%, ціна 0,10") == {"10", "100", "20", "0.1"}  # 10 ≠ 100 ≠ 1


def test_invented_number_is_caught():
    """Модель написала «7 днів», а в договорі 14 і 10 — пояснення відкидається."""
    change = Change(
        change="changed",
        assessment="bad",
        topic="Порядок розрахунків",
        clause_old="3.1",
        clause_new="3.1",
        quote_old="Покупець оплачує протягом 14 банківських днів.",
        quote_new="Покупець оплачує протягом 10 банківських днів.",
        summary="Строк оплати скорочено з 14 до 7 днів.",
        source="llm",
    )
    [checked] = verify_changes([change], {"3.1": change.quote_old}, {"3.1": change.quote_new}, get_lang("uk"))
    assert checked.verified is False
    assert "7" not in checked.summary


def test_honest_summary_passes():
    change = Change(
        change="changed",
        assessment="bad",
        topic="Порядок розрахунків",
        clause_old="3.1",
        clause_new="3.1",
        quote_old="Покупець оплачує протягом 14 банківських днів.",
        quote_new="Покупець оплачує протягом 10 банківських днів.",
        summary="Строк оплати скорочено з 14 до 10 днів.",
        source="llm",
    )
    [checked] = verify_changes([change], {"3.1": change.quote_old}, {"3.1": change.quote_new}, get_lang("uk"))
    assert checked.verified is True


def test_quote_must_match_document():
    change = Change(
        change="changed",
        topic="x",
        clause_old="3.1",
        clause_new="3.1",
        quote_old="чужий текст",
        quote_new="b",
        assessment="neutral",
    )
    [checked] = verify_changes([change], {"3.1": "справжній текст"}, {"3.1": "b"}, get_lang("uk"))
    assert checked.verified is False


@needs_db
def test_stored_comparison_zo():
    """Збережене порівняння «Зернового Обрію» (без виклику моделі)."""
    result = client.get("/api/contracts/ZO/compare").json()
    by_place = {(c["clause_old"], c["clause_new"]): c for c in result["changes"]}
    assert by_place[("3.1", "3.1")]["assessment"] == "bad"  # оплата 14 → 10 днів
    assert by_place[(None, "6.1")]["assessment"] == "good"  # нова знижка
    assert by_place[("6", "7")]["change"] == "renumbered"
    assert all(c["verified"] for c in result["changes"])


@needs_db
def test_hidden_vat_trap_vf():
    result = client.get("/api/contracts/VF/compare").json()
    vat = next(c for c in result["changes"] if c["clause_new"] == "2.1")
    assert vat["assessment"] == "bad"
    assert vat["source"] == "code"  # ПДВ оцінює код, не модель


@needs_db
def test_unknown_supplier_is_404():
    assert client.get("/api/contracts/XX/compare").status_code == 404


@needs_db
@needs_llm
def test_search_by_meaning_respects_date():
    """Запитання без слів «оплата» і «банківських» знаходить пункт про оплату; дата вибирає редакцію."""
    today = client.get("/api/contracts/search", params={"q": "скільки днів у нас є, щоб заплатити", "supplier": "ZO"})
    february = client.get(
        "/api/contracts/search",
        params={"q": "скільки днів у нас є, щоб заплатити", "supplier": "ZO", "on": "2026-02-15"},
    )
    assert today.json()[0]["clause_no"] == "3.1" and "10 банківських" in today.json()[0]["body"]
    assert february.json()[0]["version"] == 1 and "14 банківських" in february.json()[0]["body"]


def test_contract_upload_can_be_disabled():
    app.dependency_overrides[get_settings] = lambda: Settings(allow_uploads=False)
    try:
        response = client.post("/api/contracts", files={"file": ("c.pdf", b"%PDF", "application/pdf")})
        assert response.status_code == 403
    finally:
        app.dependency_overrides.clear()
