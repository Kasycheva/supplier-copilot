"""Тесты шага «Проверить накладную» (validate.py пишет Мария).

Пока функция не написана, тесты помечены как «ожидаемо падают» (xfail) и не ломают общий прогон.
Когда все тесты пройдут — удалите строку pytestmark ниже.
"""

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from supplier_copilot.invoices.extract_pdf import extract_pdf
from supplier_copilot.invoices.schemas import ExtractedInvoice, ExtractedLine
from supplier_copilot.invoices.validate import check_invoice

pytestmark = pytest.mark.xfail(reason="validate.py пишет Мария", strict=False)  # ← удалить, когда всё PASSED

RATE = Decimal("20")
GENERATED = Path(__file__).resolve().parents[2] / "data" / "ua" / "generated"


def make_invoice(**changes) -> ExtractedInvoice:
    """Правильная накладная: 8 × 1100 + 2 × 980 = 10 760, ПДВ 2 152, всього 12 912."""
    data = {
        "number": "ЗО-00001",
        "invoice_date": date(2026, 1, 5),
        "supplier_name": "ТОВ «Зерновий Обрій»",
        "delivery_to": "Ваш Хліб Центральний",
        "lines": [
            ExtractedLine(
                line_no=1,
                kind="goods",
                written_name="Борошно пш. в/г 50кг",
                unit="мішок",
                qty=Decimal("8"),
                price=Decimal("1100.00"),
                amount=Decimal("8800.00"),
            ),
            ExtractedLine(
                line_no=2,
                kind="goods",
                written_name="Борошно пш. 1 ґат. 50кг",
                unit="мішок",
                qty=Decimal("2"),
                price=Decimal("980.00"),
                amount=Decimal("1960.00"),
            ),
        ],
        "subtotal": Decimal("10760.00"),
        "vat": Decimal("2152.00"),
        "total": Decimal("12912.00"),
        "vat_shown": True,
    }
    data.update(changes)
    return ExtractedInvoice(**data)


def codes(issues):
    return sorted(i.code for i in issues)


def test_correct_invoice_has_no_issues():
    assert check_invoice(make_invoice(), vat_payer=True, vat_rate=RATE) == []


def test_wrong_line_amount():
    inv = make_invoice()
    inv.lines[1].amount = Decimal("2060.00")  # 2 × 980 = 1960, а написано 2060
    issues = check_invoice(inv, vat_payer=True, vat_rate=RATE)
    assert "line_amount" in codes(issues)
    assert next(i for i in issues if i.code == "line_amount").line_no == 2


def test_wrong_subtotal():
    issues = check_invoice(
        make_invoice(subtotal=Decimal("10860.00"), vat=Decimal("2172.00"), total=Decimal("13032.00")),
        vat_payer=True,
        vat_rate=RATE,
    )
    assert codes(issues) == ["subtotal"]


def test_vat_from_non_payer():
    issues = check_invoice(make_invoice(), vat_payer=False, vat_rate=RATE)
    assert codes(issues) == ["vat_non_payer"]


def test_non_payer_without_vat_is_fine():
    inv = make_invoice(vat=Decimal("0.00"), total=Decimal("10760.00"), vat_shown=False)
    assert check_invoice(inv, vat_payer=False, vat_rate=RATE) == []


def test_wrong_vat_amount():
    issues = check_invoice(
        make_invoice(vat=Decimal("2000.00"), total=Decimal("12760.00")), vat_payer=True, vat_rate=RATE
    )
    assert codes(issues) == ["vat"]


def test_wrong_total():
    issues = check_invoice(make_invoice(total=Decimal("13000.00")), vat_payer=True, vat_rate=RATE)
    assert codes(issues) == ["total"]


def test_discount_line_is_not_an_error():
    lines = make_invoice().lines + [
        ExtractedLine(
            line_no=3,
            kind="discount",
            written_name="Знижка 3%",
            unit="",
            qty=Decimal("1"),
            price=Decimal("-322.80"),
            amount=Decimal("-322.80"),
        )
    ]
    inv = make_invoice(lines=lines, subtotal=Decimal("10437.20"), vat=Decimal("2087.44"), total=Decimal("12524.64"))
    assert check_invoice(inv, vat_payer=True, vat_rate=RATE) == []


def test_messages_are_filled():
    inv = make_invoice()
    inv.lines[0].amount = Decimal("9200.00")
    for issue in check_invoice(inv, vat_payer=True, vat_rate=RATE):
        assert len(issue.message) > 10


# --- На настоящих сгенерированных накладных ---


def _discrepancy(scenario_id):
    data = json.loads((GENERATED / "expected" / "discrepancies.json").read_text(encoding="utf-8"))
    return next(d for d in data if d["id"] == scenario_id)


def test_finds_planted_arithmetic_error():
    d = _discrepancy("D06")  # ЦП: сумма строки на 100 грн больше
    inv = extract_pdf((GENERATED / d["invoice_file"]).read_bytes())
    issues = check_invoice(inv, vat_payer=True, vat_rate=RATE)
    assert any(i.code == "line_amount" and i.line_no == d["line"] for i in issues)


def test_finds_planted_vat_from_non_payer():
    d = _discrepancy("D03")  # ФОП «Пак-Майстер» выставил ПДВ
    inv = extract_pdf((GENERATED / d["invoice_file"]).read_bytes())
    assert "vat_non_payer" in codes(check_invoice(inv, vat_payer=False, vat_rate=RATE))
