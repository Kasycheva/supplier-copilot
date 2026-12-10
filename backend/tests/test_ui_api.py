"""API для інтерфейсу: налаштування вітрини, довідники, накладні, прогін прикладу без запису в базу."""

from decimal import Decimal

import psycopg
import pytest
from fastapi.testclient import TestClient

from supplier_copilot.api.main import app
from supplier_copilot.config import Settings, get_settings

settings = Settings()
needs_db = pytest.mark.skipif(settings.database_url_app is None, reason="немає підключення до бази в backend/.env")
client = TestClient(app)


def test_config_hides_contact_button_when_not_set():
    app.dependency_overrides[get_settings] = lambda: Settings(contact_url=None, allow_uploads=False, environment="demo")
    try:
        cfg = client.get("/api/config").json()
    finally:
        app.dependency_overrides.clear()
    assert cfg["contact_url"] is None and cfg["allow_uploads"] is False
    assert cfg["currency"] == "UAH" and cfg["company"]
    assert not any(
        "key" in k.lower() or "url" in k.lower() and k != "contact_url" for k in cfg
    )  # секретів у налаштуваннях вітрини немає


@needs_db
def test_catalog_for_filters():
    cat = client.get("/api/catalog").json()
    assert len(cat["suppliers"]) == 6 and len(cat["locations"]) == 3
    assert cat["months"][0] == "2026-01" and cat["months"][-1] == "2026-06"


@needs_db
def test_invoice_list_filters_and_detail():
    issues = client.get("/api/invoices", params={"only_issues": True, "limit": 100}).json()
    assert issues["total"] == 18
    assert all(i["findings"] >= 1 for i in issues["items"])
    by_supplier = client.get("/api/invoices", params={"supplier": "VF", "month": "2026-02", "limit": 100}).json()
    assert by_supplier["total"] > 0 and {i["supplier_code"] for i in by_supplier["items"]} == {"VF"}

    detail = client.get(f"/api/invoices/{issues['items'][0]['id']}").json()
    assert detail["lines"] and detail["findings"]
    assert client.get("/api/invoices/999999").status_code == 404
    assert client.get("/api/invoices", params={"month": "март"}).status_code == 422


@needs_db
def test_demo_run_finds_issue_and_writes_nothing():
    """Прогін прикладу: граф розпізнає й перевіряє приклад, але в базі нічого не змінюється."""

    def counts():
        with psycopg.connect(settings.database_url_app.get_secret_value()) as conn:
            return conn.execute(
                "SELECT (SELECT count(*) FROM core.invoices), (SELECT count(*) FROM core.documents),"
                " (SELECT count(*) FROM core.invoice_lines)"
            ).fetchone()

    keys = {s["key"] for s in client.get("/api/invoices/samples").json()}
    assert {"arithmetic", "vat_non_payer", "non_contract", "photo"} <= keys
    before = counts()
    result = client.post("/api/invoices/demo-run", json={"sample": "arithmetic"}).json()
    assert result["demo"] is True and result["review"]["extract_method"] == "pdf"
    assert "line_amount" in {i["code"] for i in result["review"]["issues"]}
    assert "duplicate_number" not in {i["code"] for i in result["review"]["issues"]}  # приклад уже в базі — це не дубль
    assert counts() == before
    assert client.post("/api/invoices/demo-run", json={"sample": "nope"}).status_code == 404


@needs_db
@pytest.mark.parametrize(("dataset", "locations"), [("ua", ["CEN", "DNP", "OBL"]), ("en", ["SMI", "RAT", "DOC"])])
def test_overview_by_location_adds_up_to_the_total(dataset, locations):
    """Огляд по кожному об'єкту разом дає загальний огляд: накладні, закупівлі, переплата."""
    headers = {"X-Dataset": dataset}
    total = client.get("/api/analytics/overview", headers=headers).json()
    parts = [client.get("/api/analytics/overview", params={"location": c}, headers=headers).json() for c in locations]
    assert sum(p["invoices"] for p in parts) == total["invoices"]
    assert sum(Decimal(p["purchases_total"]) for p in parts) == Decimal(total["purchases_total"])
    assert sum(Decimal(p["under_question"]) for p in parts) == Decimal(total["under_question"])
    findings = client.get("/api/analytics/findings", headers=headers).json()
    by_location = [
        client.get("/api/analytics/findings", params={"location": c}, headers=headers).json() for c in locations
    ]
    assert sum(len(x) for x in by_location) == len(findings)
