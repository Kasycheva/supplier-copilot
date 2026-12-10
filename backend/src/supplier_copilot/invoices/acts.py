"""Акти про розбіжності під час приймання: розпізнавання (pdfplumber) і запис у базу.

Акт — документ складу: «у накладній 25 кг, прийняли 23,4». Без нього недовіз і пересорт не знайти.
"""

from __future__ import annotations

import io
import re

import pdfplumber
import psycopg

from supplier_copilot.invoices.normalize import Catalog, match_line
from supplier_copilot.invoices.schemas import ExtractedLine
from supplier_copilot.lang import Lang, NotRecognized


def extract_act(content: bytes, L: Lang) -> dict:
    with pdfplumber.open(io.BytesIO(content)) as doc:
        text = "\n".join(p.extract_text() or "" for p in doc.pages)
        tables = [t for p in doc.pages for t in p.extract_tables()]
    P = "parse.act"
    number = L.rx(f"{P}.number").search(text)
    day = L.rx(f"{P}.date").search(text)
    act_date = L.date_from_match(day) if day else None
    invoice = L.rx(f"{P}.invoice", re.MULTILINE).search(text)
    supplier = L.rx(f"{P}.supplier", re.MULTILINE).search(text)
    location = L.rx(f"{P}.location", re.MULTILINE).search(text)
    header = L.raw("act.columns")[0]
    table = next((t for t in tables if t and (t[0][0] or "").strip() == header), None)
    if not (number and act_date and invoice and supplier and location and table):
        raise NotRecognized("це не акт про розбіжності знайомого вигляду")
    lines = []
    for row in table[1:]:
        cells = [(c or "").replace("\n", " ").strip() for c in row]
        if cells and cells[0].isdigit():
            lines.append(
                {
                    "line_no": int(cells[0]),
                    "written_name": cells[1],
                    "unit": cells[2],
                    "invoiced_qty": L.parse_amount(cells[3]),
                    "actual_qty": L.parse_amount(cells[4]),
                    "note": cells[6],
                }
            )
    return {
        "number": number.group("number"),
        "act_date": act_date,
        "invoice_number": invoice.group("number"),
        "supplier_name": supplier.group("name").strip(),
        "location_name": location.group("name").strip(),
        "lines": lines,
    }


def save_act(conn: psycopg.Connection, act: dict, catalog: Catalog, document_id: int) -> int | None:
    """Записує акт, якщо такого номера ще немає. Повертає id або None (уже був)."""
    if conn.execute("SELECT 1 FROM core.acts WHERE number = %s", (act["number"],)).fetchone():
        return None
    supplier = catalog.supplier_by_name(act["supplier_name"])
    location = catalog.location_by_text(act["location_name"])
    if supplier is None or location is None:
        raise NotRecognized("не вдалося визначити постачальника або об'єкт акта")
    invoice = conn.execute(
        "SELECT id FROM core.invoices WHERE supplier_id = %s AND number = %s ORDER BY id LIMIT 1",
        (catalog.suppliers[supplier]["id"], act["invoice_number"]),
    ).fetchone()
    with conn.transaction():
        act_id = conn.execute(
            "INSERT INTO core.acts (number, act_date, invoice_id, supplier_id, location_id, document_id)"
            " VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
            (
                act["number"],
                act["act_date"],
                invoice[0] if invoice else None,
                catalog.suppliers[supplier]["id"],
                catalog.locations[location]["id"],
                document_id,
            ),
        ).fetchone()[0]
        for ln in act["lines"]:
            probe = ExtractedLine(
                line_no=ln["line_no"],
                kind="goods",
                written_name=ln["written_name"],
                unit=ln["unit"],
                qty=1,
                price=0,
                amount=0,
            )
            m = match_line(probe, supplier, catalog)
            conn.execute(
                "INSERT INTO core.act_lines (act_id, line_no, written_name, product_id, unit, invoiced_qty,"
                " actual_qty, note) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                (
                    act_id,
                    ln["line_no"],
                    ln["written_name"],
                    catalog.products[m.product_code]["id"] if m.product_code else None,
                    ln["unit"],
                    ln["invoiced_qty"],
                    ln["actual_qty"],
                    ln["note"],
                ),
            )
    return act_id
