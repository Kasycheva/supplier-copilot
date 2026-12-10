"""Тести генератора вигаданих даних: правильність чисел, еталон, відтворюваність, читабельність PDF."""

from decimal import Decimal
from pathlib import Path

import pdfplumber
import pytest
import yaml

from supplier_copilot.datagen.contracts import build_contract, compare_contracts
from supplier_copilot.datagen.loader import load_dataset
from supplier_copilot.datagen.money import money, vat_of
from supplier_copilot.datagen.pdf import render_invoice
from supplier_copilot.datagen.simulate import Simulator
from supplier_copilot.lang import get_lang

UA = Path(__file__).resolve().parents[2] / "data" / "ua"


@pytest.fixture(scope="module")
def ds():
    return load_dataset(UA)


@pytest.fixture(scope="module")
def result(ds):
    return Simulator(ds).run()


def test_money_format():
    assert get_lang("uk").money(Decimal("1150.5")) == "1 150,50"
    assert get_lang("uk").money(Decimal("-325.2")) == "-325,20"
    assert money("2.345") == Decimal("2.35")  # половина вгору, як у бухгалтерії


def test_same_seed_gives_same_data(ds, result):
    again = Simulator(ds).run()
    assert [i.model_dump() for i in again.invoices] == [i.model_dump() for i in result.invoices]


def test_volume_matches_spec(result):
    suppliers = {i.supplier for i in result.invoices}
    assert suppliers == {"ZO", "VF", "CP", "PS", "PM", "CZ"}
    assert 400 <= len(result.invoices) <= 520


def test_clean_invoices_are_arithmetically_correct(ds, result):
    """У накладних без закладених помилок: сума рядка = к-сть × ціна, підсумки й ПДВ сходяться."""
    flagged = {d.invoice_file for d in result.discrepancies}
    rate = ds.company.vat_rate
    for inv in result.invoices:
        if inv.file in flagged:
            continue
        for ln in inv.lines:
            assert ln.amount == money(ln.qty * ln.price), (inv.number, ln.name)
        assert inv.subtotal == sum(ln.amount for ln in inv.lines)
        assert inv.vat == (vat_of(inv.subtotal, rate) if ds.supplier(inv.supplier).vat_payer else 0)
        assert inv.total == inv.subtotal + inv.vat


def test_clean_invoices_use_contract_prices(ds, result):
    flagged = {d.invoice_file for d in result.discrepancies}
    sim = Simulator(ds)
    for inv in result.invoices:
        if inv.file in flagged:
            continue
        s = ds.supplier(inv.supplier)
        for ln in inv.lines:
            if ln.kind == "goods":
                assert ln.price == sim.invoice_price(s, ln.product, inv.date, inv.contract_version), inv.number


def test_every_scenario_is_planted(ds, result):
    planted = {d.id.split("-")[0] for d in result.discrepancies}
    assert planted == {sc.id for sc in ds.scenarios}


def test_discrepancies_point_to_real_documents(result):
    invoices = {i.file: i for i in result.invoices}
    acts = {a.number for a in result.acts}
    for d in result.discrepancies:
        inv = invoices[d.invoice_file]
        assert inv.number == d.invoice_number
        if d.line is not None:
            assert 1 <= d.line <= len(inv.lines)
        if d.act_number:
            assert d.act_number in acts
        assert d.overpayment > 0, d.id


def test_known_overpayments(result):
    """Кілька випадків, порахованих вручну."""
    by_id = {d.id: d for d in result.discrepancies}
    # 8 мішків × (1150 − 1100) × 1,2 ПДВ
    assert by_id["D01-CEN"].overpayment == Decimal("480.00")
    # 100 грн зайвих у сумі рядка × 1,2 ПДВ
    assert by_id["D06"].overpayment == Decimal("120.00")
    # доставка 300 грн × 1,2 ПДВ
    assert by_id["D08"].overpayment == Decimal("360.00")
    # пересорт: 8 мішків × (1180 − 1040) × 1,2
    assert by_id["D12"].overpayment == Decimal("1344.00")


def test_contract_changes_catch_hidden_vat_trap(ds):
    """VF: ціни в 2-й редакції на вигляд нижчі, але вони без ПДВ — фактично дорожчі."""
    changes = compare_contracts(ds, ds.supplier("VF"))
    vat = next(c for c in changes if c.topic == "ПДВ у цінах")
    assert vat.assessment == "bad"
    butter = next(c for c in changes if "Масло" in c.topic)
    assert butter.assessment == "bad"  # 420 з ПДВ → 360 без ПДВ = 432 з ПДВ


def test_contract_renumbering_is_neutral(ds):
    changes = compare_contracts(ds, ds.supplier("ZO"))
    renumbered = [c for c in changes if c.change == "renumbered"]
    assert renumbered and all(c.assessment == "neutral" for c in renumbered)
    assert build_contract(ds, ds.supplier("ZO"), 2).clause("discount.volume").number == "6.1"


def test_invoice_pdf_is_readable(ds, result, tmp_path):
    """Кирилиця й суми читаються з PDF так само, як були записані."""
    inv = next(i for i in result.invoices if i.supplier == "PS")
    loc = ds.location(inv.location)
    path = tmp_path / "invoice.pdf"
    render_invoice(inv, ds.supplier(inv.supplier), ds.company, loc.name, loc.address, path)
    with pdfplumber.open(path) as doc:
        text = doc.pages[0].extract_text()
    assert f"ВИДАТКОВА НАКЛАДНА № {inv.number}" in text
    assert get_lang("uk").money(inv.total) in text
    for ln in inv.lines:
        assert ln.name in text


def test_invoice_pdf_is_reproducible(ds, result, tmp_path):
    inv = result.invoices[0]
    loc = ds.location(inv.location)
    a, b = tmp_path / "a.pdf", tmp_path / "b.pdf"
    for path in (a, b):
        render_invoice(inv, ds.supplier(inv.supplier), ds.company, loc.name, loc.address, path)
    assert a.read_bytes() == b.read_bytes()


def test_loader_reports_broken_reference(tmp_path):
    for name in ("company.yaml", "catalog.yaml", "suppliers.yaml", "scenarios.yaml"):
        (tmp_path / name).write_text((UA / name).read_text(encoding="utf-8"), encoding="utf-8")
    scenarios = yaml.safe_load((tmp_path / "scenarios.yaml").read_text(encoding="utf-8"))
    scenarios["discrepancies"][0]["product"] = "NO-SUCH-PRODUCT"
    (tmp_path / "scenarios.yaml").write_text(yaml.safe_dump(scenarios, allow_unicode=True), encoding="utf-8")
    with pytest.raises(ValueError, match="NO-SUCH-PRODUCT"):
        load_dataset(tmp_path)
