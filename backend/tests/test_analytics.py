"""Звірка з договором та аналітика: еталон розбіжностей, умови договорів, API, джерела."""

import json
from decimal import Decimal
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient

from supplier_copilot.analytics.reconcile import reconcile
from supplier_copilot.api.main import app
from supplier_copilot.config import DATA_ROOT, Settings
from supplier_copilot.contracts.extract import extract_contract
from supplier_copilot.contracts.terms import extract_terms
from supplier_copilot.datagen.loader import load_dataset
from supplier_copilot.lang import get_lang
from supplier_copilot.scope import Scope

settings = Settings()
needs_db = pytest.mark.skipif(settings.database_url_app is None, reason="немає підключення до бази в backend/.env")
GENERATED = DATA_ROOT / "ua" / "generated"
# Підсумок «під питанням» — з еталона генератора, а не числом у коді: тест не ламається під час перегенерації даних
EXPECTED_TOTAL = Decimal(
    json.loads((GENERATED / "expected" / "summary.json").read_text(encoding="utf-8"))["overpayment_total"]
)
client = TestClient(app)


@pytest.mark.parametrize("path", sorted((GENERATED / "contracts").glob("*.pdf")), ids=lambda p: p.stem)
def test_terms_are_extracted_from_clauses(path: Path):
    ds = load_dataset(DATA_ROOT / "ua")
    expected = ds.supplier(path.stem.split("-")[0]).terms(int(path.stem[-1]))
    L = get_lang("uk")
    terms = extract_terms([c.model_dump() for c in extract_contract(path.read_bytes(), L).clauses], L)
    assert terms.payment_days == expected.payment_days
    assert terms.delivery_free_from == expected.delivery_free_from
    assert terms.delivery_always_free == (expected.delivery_free_from is None)
    assert terms.min_order == expected.min_order
    assert (terms.discount is None) == (expected.discount is None)
    if expected.discount:
        assert (terms.discount.percent, terms.discount.min_units) == (
            expected.discount.percent,
            expected.discount.min_units,
        )


@needs_db
def test_reconciliation_matches_reference_exactly():
    """Усі закладені розбіжності знайдено, кожна сума переплати збігається до копійки, зайвих немає."""
    with Scope.of(settings, "ua").connect("app", autocommit=True) as conn:
        findings = reconcile(conn, Scope.of(settings, "ua"))
        invoice_numbers = dict(conn.execute("SELECT id, number FROM core.invoices").fetchall())
    expected = json.loads((GENERATED / "expected" / "discrepancies.json").read_text(encoding="utf-8"))
    # Одна розбіжність може займати кілька рядків накладної: переплата на першому, на решті 0
    by_case: dict[tuple[str, str], Decimal] = {}
    for f in findings:
        key = (f.kind, invoice_numbers[f.invoice_id])
        by_case[key] = by_case.get(key, Decimal(0)) + f.overpayment
    ours = sorted((kind, number, amount) for (kind, number), amount in by_case.items())
    reference = sorted((e["kind"], e["invoice_number"], Decimal(e["overpayment"])) for e in expected)
    assert ours == reference
    assert sum(f.overpayment for f in findings) == EXPECTED_TOTAL


@needs_db
def test_overview_api():
    o = client.get("/api/analytics/overview").json()
    assert o["invoices"] == 466
    assert Decimal(str(o["under_question"])) == EXPECTED_TOTAL
    changes = [Decimal(str(p["change_pct"])) for p in o["price_changes"]]
    assert changes == sorted(changes, reverse=True) and changes[0] > 0  # спершу те, що подорожчало найбільше
    assert {c["supplier_code"] for c in o["contract_changes"]} == {"ZO", "VF", "CP", "PS", "PM", "CZ"}


@needs_db
def test_price_history_shows_double_vat_spike():
    """Подвійний ПДВ у масла в лютому видно на графіку ціни."""
    months = {
        m["month"][:7]: Decimal(str(m["avg_price"]))
        for m in client.get("/api/analytics/prices/BUTTER").json()["months"]
    }
    assert months["2026-01"] == Decimal("350.00")
    assert months["2026-02"] > Decimal("350.00")


@needs_db
def test_spend_adds_up():
    by_location = client.get("/api/analytics/spend", params={"by": "location"}).json()
    by_category = client.get("/api/analytics/spend", params={"by": "category"}).json()
    assert sum(Decimal(str(r["amount"])) for r in by_location) == sum(Decimal(str(r["amount"])) for r in by_category)


@needs_db
def test_new_items_and_unknown_product():
    names = {r["product_name"] or r["written_name"] for r in client.get("/api/analytics/new-items").json()}
    assert "Губки для миття посуду, уп. 10 шт" in names
    assert client.get("/api/analytics/prices/NO-SUCH").status_code == 404


@needs_db
def test_every_finding_opens_its_source_document():
    findings = client.get("/api/analytics/findings").json()
    assert len(findings) == 18
    first = findings[0]
    pdf = client.get(f"/api/documents/{first['invoice_document_id']}")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    acts = [f for f in findings if f["act_number"]]
    assert acts and all(f["act_document_id"] for f in acts)


@needs_db
def test_agent_sees_findings():
    with psycopg.connect(settings.database_url_agent.get_secret_value()) as conn:
        total = conn.execute("SELECT sum(overpayment) FROM agent.findings").fetchone()[0]
    assert total == EXPECTED_TOTAL


@needs_db
def test_supplier_comparison_counts_vat():
    """Пакети: у ФОП цифра вища (1,55 проти 1,35), але він без ПДВ — реально дешевше (1,55 проти 1,62)."""
    rows = [r for r in client.get("/api/analytics/suppliers/compare").json() if r["product_code"] == "BAG-BREAD"]
    by_supplier = {r["supplier_code"]: r for r in rows}
    assert Decimal(str(by_supplier["PM"]["avg_price"])) > Decimal(str(by_supplier["PS"]["avg_price"]))
    assert Decimal(str(by_supplier["PM"]["avg_price_with_vat"])) < Decimal(str(by_supplier["PS"]["avg_price_with_vat"]))
    assert rows[0]["supplier_code"] == "PM"  # сортування — за тим, що реально платимо
