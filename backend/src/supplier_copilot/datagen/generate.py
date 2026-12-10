"""Генерація набору: довідники → PDF і еталон у data/<набір>/generated/."""

from __future__ import annotations

import json
import random
import shutil
from decimal import Decimal
from pathlib import Path

from pydantic import BaseModel

from supplier_copilot.datagen.contracts import build_contract, compare_contracts
from supplier_copilot.datagen.loader import load_dataset
from supplier_copilot.datagen.money import money
from supplier_copilot.datagen.pdf import (
    render_act,
    render_contract,
    render_invoice,
    render_price_notice,
)
from supplier_copilot.datagen.photos import photo_from_pdf
from supplier_copilot.datagen.simulate import Simulator

MARKER = ".generated"  # папку з цим файлом генератор може безпечно очищати
PHOTO_COUNT = 6


def _dump(path: Path, data: object) -> None:
    def default(o: object) -> object:
        if isinstance(o, BaseModel):
            return o.model_dump(mode="json", by_alias=True)
        if isinstance(o, Decimal):
            return str(o)
        raise TypeError(type(o))

    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, ensure_ascii=False, indent=2, default=default) + "\n"
    # newline="\n": однакові байти на Windows і Linux (інакше Windows пише \r\n)
    path.write_text(text, encoding="utf-8", newline="\n")


def _prepare(out: Path) -> None:
    if out.exists():
        if not (out / MARKER).exists():
            raise RuntimeError(f"{out} існує, але створена не генератором — не чіпаю")
        shutil.rmtree(out)
    out.mkdir(parents=True)
    note = "Папку створює генератор і очищає під час повторного запуску.\n"
    (out / MARKER).write_text(note, encoding="utf-8", newline="\n")


def generate(data_dir: Path, *, photos: bool = True) -> dict:
    ds = load_dataset(data_dir)
    out = data_dir / "generated"
    _prepare(out)
    company = ds.company
    locations = {loc.code: loc for loc in company.locations}

    # Договори та еталон змін
    changes = []
    for s in ds.suppliers:
        for version in (1, 2):
            contract = build_contract(ds, s, version)
            path = out / "contracts" / f"{s.code}-contract-v{version}.pdf"
            path.parent.mkdir(parents=True, exist_ok=True)
            render_contract(contract, company, path)
        changes.extend(compare_contracts(ds, s))

    # Повідомлення про зміну цін
    notices = []
    for s in ds.suppliers:
        for n in s.price_notices:
            contract = build_contract(ds, s, 2)
            clause = contract.clause("price.change")
            old = next(i.price_v2 for i in s.spec if i.product == n.product)
            path = out / "letters" / f"{s.code}-price-notice-{n.date:%Y-%m-%d}.pdf"
            path.parent.mkdir(parents=True, exist_ok=True)
            render_price_notice(n, s, company, ds.product(n.product).name, old, clause.number, path)
            notices.append(
                {
                    "supplier": s.code,
                    "file": str(path.relative_to(out).as_posix()),
                    **n.model_dump(mode="json"),
                }
            )

    # Накладні, акти, еталон розбіжностей
    result = Simulator(ds).run()
    for inv in result.invoices:
        loc = locations[inv.location]
        path = out / inv.file
        path.parent.mkdir(parents=True, exist_ok=True)
        render_invoice(inv, ds.supplier(inv.supplier), company, loc.name, loc.address, path)
    for act in result.acts:
        path = out / act.file
        path.parent.mkdir(parents=True, exist_ok=True)
        render_act(act, ds.supplier(act.supplier), company, locations[act.location].name, path)

    # Фото: кілька різних постачальників, зокрема накладна з розбіжністю
    photo_files = []
    plan = company.photos
    if photos and plan:
        rng = random.Random(company.seed + 1)
        flagged = {d.invoice_file for d in result.discrepancies}
        picks = [next(i for i in result.invoices if i.file in flagged and i.supplier == plan.flagged_supplier)]
        for code in plan.suppliers:
            picks.append(
                next(
                    i
                    for i in result.invoices
                    if i.supplier == code and i.file not in flagged and i.date.month == plan.month
                )
            )
        for inv in picks[:PHOTO_COUNT]:
            name = Path(inv.file).stem + ".jpg"
            photo_from_pdf(out / inv.file, out / "photos" / name, rng)
            photo_files.append({"photo": f"photos/{name}", "invoice_file": inv.file, "invoice_number": inv.number})

    total = money(sum((d.overpayment for d in result.discrepancies), Decimal(0)))
    summary = {
        "company": company.name,
        "period": company.period.model_dump(mode="json"),
        "invoices": len(result.invoices),
        "acts": len(result.acts),
        "contracts": len(ds.suppliers) * 2,
        "price_notices": len(notices),
        "photos": len(photo_files),
        "discrepancies": len(result.discrepancies),
        "overpayment_total": str(total),
        "purchases_total": str(money(sum((i.total for i in result.invoices if not i.duplicate_of), Decimal(0)))),
    }
    _dump(out / "expected" / "summary.json", summary)
    _dump(out / "expected" / "invoices.json", result.invoices)
    _dump(out / "expected" / "acts.json", result.acts)
    _dump(out / "expected" / "discrepancies.json", result.discrepancies)
    _dump(out / "expected" / "contract_changes.json", changes)
    _dump(out / "expected" / "price_notices.json", notices)
    _dump(out / "expected" / "photos.json", photo_files)
    return summary
