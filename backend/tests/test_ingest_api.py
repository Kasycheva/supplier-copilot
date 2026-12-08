"""API загрузки накладной: пауза на подтверждение человеком и продолжение (настоящая база Neon).

Каждый тест убирает за собой: тестовую накладную, файл и сохранённую паузу.
"""

from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.postgres import PostgresSaver

from supplier_copilot.api.main import app
from supplier_copilot.config import Settings, get_settings
from supplier_copilot.datagen.loader import load_dataset
from supplier_copilot.datagen.pdf import render_invoice
from supplier_copilot.datagen.simulate import Simulator
from supplier_copilot.db.admin import DATA_ROOT

settings = Settings()
needs_db = pytest.mark.skipif(settings.database_url_app is None, reason="нет строк подключения к базе в backend/.env")
client = TestClient(app)
GENERATED = DATA_ROOT / "ua" / "generated"


@pytest.fixture
def fresh_pdf(tmp_path) -> tuple[bytes, str]:
    """Новая накладная ZO с номером, которого нет в базе."""
    ds = load_dataset(DATA_ROOT / "ua")
    inv = next(i for i in Simulator(ds).run().invoices if i.supplier == "ZO")
    inv = inv.model_copy(update={"number": "ЗО-TEST-01"})
    loc = ds.location(inv.location)
    path = tmp_path / "test.pdf"
    render_invoice(inv, ds.supplier("ZO"), ds.company, loc.name, loc.address, path)
    return path.read_bytes(), inv.number


@pytest.fixture
def cleanup():
    threads: list[str] = []
    yield threads
    url = settings.database_url_app.get_secret_value()
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute("DELETE FROM core.invoices WHERE number LIKE 'ЗО-TEST-%'")
        conn.execute(
            "DELETE FROM core.documents d WHERE d.file_name = 'test.pdf'"
            " AND NOT EXISTS (SELECT 1 FROM core.invoices i WHERE i.document_id = d.id)"
        )
    with PostgresSaver.from_conn_string(url) as cp:
        for t in threads:
            cp.delete_thread(t)


def upload(content: bytes, name="test.pdf", mime="application/pdf"):
    return client.post("/api/invoices", files={"file": (name, content, mime)})


def test_uploads_can_be_disabled_on_server():
    app.dependency_overrides[get_settings] = lambda: Settings(allow_uploads=False)
    try:
        assert upload(b"%PDF-1.4").status_code == 403
    finally:
        app.dependency_overrides.clear()


def test_only_pdf_and_images_accepted():
    assert upload(b"hello", name="x.txt", mime="text/plain").status_code == 415


@needs_db
def test_same_file_twice_is_refused():
    already_loaded = sorted((GENERATED / "invoices" / "2026-01").glob("*.pdf"))[0].read_bytes()
    response = upload(already_loaded)
    assert response.status_code == 409


@needs_db
def test_pause_then_reject(fresh_pdf, cleanup):
    content, number = fresh_pdf
    first = upload(content).json()
    cleanup.append(first["thread_id"])
    assert first["status"] == "review"
    review = first["review"]
    assert review["extracted"]["number"] == number
    assert review["extract_method"] == "pdf"
    assert review["supplier_code"] == "ZO"
    assert all(m["method"] == "exact" for m in review["matches"] if m["product_code"])

    # Пауза переживает «перезагрузку страницы»: состояние читается заново из базы
    again = client.get(f"/api/invoices/review/{first['thread_id']}").json()
    assert again["status"] == "review"

    done = client.post(f"/api/invoices/review/{first['thread_id']}", json={"action": "reject"}).json()
    assert done == {"thread_id": first["thread_id"], "status": "rejected", "invoice_id": None}

    # Повторное решение по уже закрытой паузе не принимается
    assert client.post(f"/api/invoices/review/{first['thread_id']}", json={"action": "confirm"}).status_code == 409


@needs_db
def test_pause_then_confirm_with_correction(fresh_pdf, cleanup):
    content, number = fresh_pdf
    first = upload(content).json()
    cleanup.append(first["thread_id"])
    # Человек исправляет товар в строке 1 (как будто сопоставление было неверным)
    done = client.post(
        f"/api/invoices/review/{first['thread_id']}",
        json={"action": "confirm", "products": {"1": "FLR-WH-1"}},
    ).json()
    assert done["status"] == "confirmed"
    with psycopg.connect(settings.database_url_app.get_secret_value()) as conn:
        code, method = conn.execute(
            "SELECT p.code, l.match_method FROM core.invoice_lines l JOIN core.products p ON p.id = l.product_id"
            " WHERE l.invoice_id = %s AND l.line_no = 1",
            (done["invoice_id"],),
        ).fetchone()
        number_in_db = conn.execute("SELECT number FROM core.invoices WHERE id = %s", (done["invoice_id"],)).fetchone()
    assert (code, method) == ("FLR-WH-1", "human")
    assert number_in_db[0] == number


def test_path_is_relative_to_repo():
    assert Path(GENERATED).exists()
