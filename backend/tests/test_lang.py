"""Мовні пакети й англійський набір: пакети мають однаковий склад, а розпізнавачі читають документи обох наборів."""

import json
import re
from decimal import Decimal

import pytest
import yaml

from supplier_copilot.config import DATA_ROOT
from supplier_copilot.contracts.extract import extract_contract
from supplier_copilot.contracts.terms import extract_terms
from supplier_copilot.datagen.contracts import build_contract
from supplier_copilot.datagen.loader import load_dataset
from supplier_copilot.invoices.acts import extract_act
from supplier_copilot.invoices.extract_pdf import extract_pdf
from supplier_copilot.invoices.validate import check_invoice
from supplier_copilot.lang import LANG_ROOT, get_lang


def _flat(node, prefix=""):
    if isinstance(node, dict):
        out = {}
        for key, value in node.items():
            out.update(_flat(value, f"{prefix}{key}."))
        return out
    return {prefix[:-1]: node}


def _pack(code):
    return _flat(yaml.safe_load((LANG_ROOT / f"{code}.yaml").read_text(encoding="utf-8")))


def test_language_packs_have_same_keys_and_placeholders():
    uk, en = _pack("uk"), _pack("en")
    assert set(uk) == set(en)
    for key in uk:
        if key.startswith("parse."):  # у виразів порівнюємо імена груп
            names = lambda v: sorted(re.findall(r"\?P<(\w+)>", str(v)))  # noqa: E731
        elif key == "dates.long":  # день у форматі «05» або «5» — залежить від мови
            continue
        else:
            names = lambda v: sorted(set(re.findall(r"\{(\w+)", str(v))))  # noqa: E731
        assert names(uk[key]) == names(en[key]), key


def test_money_and_days_follow_the_language():
    uk, en = get_lang("uk"), get_lang("en")
    assert uk.money(Decimal("1150.5")) == "1 150,50"
    assert en.money(Decimal("1150.5")) == "1,150.50"
    assert en.cur(Decimal("24.5"), "€") == "€24.50"
    assert en.parse_amount("€1,150.50") == Decimal("1150.50")
    assert uk.days(21, "calendar") == "21 календарного дня"
    assert uk.days(14, "calendar") == "14 календарних днів"
    assert en.days(1, "banking") == "1 business day"
    assert en.days(10, "banking") == "10 business days"


EN = DATA_ROOT / "en" / "generated"


@pytest.fixture(scope="module")
def ds_en():
    return load_dataset(DATA_ROOT / "en")


def test_vat_rate_resolves_item_then_group_then_company(ds_en):
    assert ds_en.product_rate("BUTTER") == Decimal("0")  # категорія «Ingredients»: 0 — теж ставка
    assert ds_en.product_rate("CROISSANT") == Decimal("13.5")  # ставка групи
    assert ds_en.product_rate("CHOC") == Decimal("23")  # ставка товару
    assert ds_en.product_rate("BAG-BREAD") == Decimal("23")  # основна ставка компанії


@pytest.mark.parametrize("number", ["CD-00048", "GM-00001", "KP-00001", "BW-00007", "HS-00055"])
def test_english_invoice_is_read_back_exactly(ds_en, number):
    L = get_lang("en")
    invoices = json.loads((EN / "expected" / "invoices.json").read_text(encoding="utf-8"))
    inv = next(i for i in invoices if i["number"] == number)
    got = extract_pdf((EN / inv["file"]).read_bytes(), L)
    assert (got.number, got.subtotal, got.vat, got.total) == (
        inv["number"],
        Decimal(inv["subtotal"]),
        Decimal(inv["vat"]),
        Decimal(inv["total"]),
    )
    assert [ln.written_name for ln in got.lines] == [ln["name"] for ln in inv["lines"]]
    if inv["vat_shown"]:
        assert [ln.vat_rate for ln in got.lines] == [Decimal(ln["vat_rate"]) for ln in inv["lines"]]


def test_english_wrong_vat_rate_is_flagged_by_check(ds_en):
    """D14: на вершковому маслі (0%) надруковано 23%."""
    L = get_lang("en")
    planted = json.loads((EN / "expected" / "discrepancies.json").read_text(encoding="utf-8"))
    d = next(x for x in planted if x["kind"] == "vat_rate_wrong")
    inv = next(
        i
        for i in json.loads((EN / "expected" / "invoices.json").read_text(encoding="utf-8"))
        if i["number"] == d["invoice_number"]
    )
    got = extract_pdf((EN / inv["file"]).read_bytes(), L)
    rates = {
        ln.line_no: (w["name"], ds_en.product_rate(w["product"]))
        for ln, w in zip(got.lines, inv["lines"], strict=True)
        if w["product"]
    }
    issues = check_invoice(got, True, ds_en.company.vat_rate, L, rates)
    assert any(i.code == "vat_rate" and i.line_no == d["line"] for i in issues)


@pytest.mark.parametrize("version", [1, 2])
@pytest.mark.parametrize("code", ["GM", "CD", "HS", "BS", "KP", "BW"])
def test_english_contract_is_read_clause_by_clause(ds_en, code, version):
    L = get_lang("en")
    doc = extract_contract((EN / "contracts" / f"{code}-contract-v{version}.pdf").read_bytes(), L)
    ref = build_contract(ds_en, ds_en.supplier(code), version)
    assert [(c.clause_no, c.body) for c in doc.clauses] == [(c.number, c.text) for s in ref.sections for c in s.clauses]
    assert [(r.name, r.price) for r in doc.spec] == [(r.name, r.price) for r in ref.spec]
    terms = extract_terms([c.model_dump() for c in doc.clauses], L)
    expected = ds_en.supplier(code).terms(version)
    assert terms.payment_days == expected.payment_days
    assert terms.delivery_free_from == expected.delivery_free_from
    assert terms.min_order == expected.min_order
    assert terms.vat_clause is not None


def test_english_acts_are_read(ds_en):
    L = get_lang("en")
    for path in sorted((EN / "acts").glob("*.pdf")):
        act = extract_act(path.read_bytes(), L)
        assert act["number"].startswith("DR-")
        assert act["lines"]


@pytest.mark.parametrize(
    ("written", "expected"),
    [("€36.16", "36.16"), ("23%", "23"), ("1,150.00", "1150.00"), ("1 150,00", "1150.00"), ("1.150,50", "1150.50")],
)
def test_numbers_written_by_the_model_with_symbols_are_cleaned(written, expected):
    """Модель на фото іноді пише «€36.16» чи «23%» — сума не змінюється, зайві символи відкидаються."""
    from supplier_copilot.invoices.schemas import _plain_number

    assert Decimal(_plain_number(written)) == Decimal(expected)
