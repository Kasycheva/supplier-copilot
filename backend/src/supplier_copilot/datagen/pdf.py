"""PDF-документи: видаткова накладна, договір поставки, акт про розбіжності, повідомлення про зміну цін."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from fpdf import FPDF
from fpdf.fonts import FontFace

from supplier_copilot.datagen.contracts import Contract
from supplier_copilot.datagen.models import Act, Company, Invoice, PriceNotice, Supplier
from supplier_copilot.datagen.money import fmt_money, fmt_qty

FONTS = Path(__file__).parent / "fonts"
GREY = (110, 110, 110)
MONTHS = [
    "січня",
    "лютого",
    "березня",
    "квітня",
    "травня",
    "червня",
    "липня",
    "серпня",
    "вересня",
    "жовтня",
    "листопада",
    "грудня",
]
# Фірмовий колір кожного постачальника (для шапки документів)
ACCENTS = {
    "ZO": (156, 110, 38),
    "VF": (38, 110, 156),
    "CP": (170, 60, 90),
    "PS": (70, 120, 60),
    "PM": (120, 90, 160),
    "CZ": (40, 140, 140),
}


def long_date(d: date) -> str:
    return f"{d.day:02d} {MONTHS[d.month - 1]} {d.year} р."


class DocPDF(FPDF):
    """Спільна основа: шрифт із кирилицею, номер сторінки внизу, фіксована дата файлу."""

    def __init__(self, doc_date: date):
        super().__init__(format="A4")
        self.add_font("noto", style="", fname=FONTS / "NotoSans-Regular.ttf")
        self.add_font("noto", style="b", fname=FONTS / "NotoSans-Bold.ttf")
        # Однакова дата всередині файлу → однаковий файл під час повторної генерації
        self.set_creation_date(datetime(doc_date.year, doc_date.month, doc_date.day, tzinfo=UTC))
        self.set_auto_page_break(auto=True, margin=18)
        self.set_margins(15, 15, 15)
        self.add_page()

    def footer(self) -> None:
        self.set_y(-12)
        self.set_font("noto", size=7)
        self.set_text_color(*GREY)
        self.cell(0, 5, f"стор. {self.page_no()}", align="C")
        self.set_text_color(0, 0, 0)

    def accent_bar(self, color: tuple[int, int, int], left: str, right: str) -> None:
        self.set_fill_color(*color)
        self.set_text_color(255, 255, 255)
        self.set_font("noto", style="b", size=10)
        self.cell(0, 8, f"  {left}", fill=True, new_x="LMARGIN", new_y="TOP")
        self.cell(0, 8, f"{right}  ", align="R", new_x="LMARGIN", new_y="NEXT")
        self.set_text_color(0, 0, 0)
        self.set_fill_color(255, 255, 255)  # інакше колір шапки «протікає» в таблиці
        self.ln(3)

    def text_line(self, text: str, size: float = 9, bold: bool = False, align: str = "L", h: float = 5) -> None:
        self.set_font("noto", style="b" if bold else "", size=size)
        self.multi_cell(0, h, text, align=align, new_x="LMARGIN", new_y="NEXT")

    def party(self, label: str, lines: list[str]) -> None:
        self.set_font("noto", style="b", size=9)
        self.cell(28, 5, label)
        self.set_font("noto", size=9)
        self.multi_cell(0, 5, "\n".join(lines), new_x="LMARGIN", new_y="NEXT")
        self.ln(1)

    def signatures(self, left: str, right: str) -> None:
        """Дві колонки підписів. Якщо місця мало — обидві цілком на нову сторінку."""
        lines = max(left.count("\n"), right.count("\n")) + 1
        needed = 10 + lines * 5 + 4
        if self.get_y() + needed > self.h - self.b_margin:
            self.add_page()
        self.ln(10)
        y = self.get_y()
        self.set_font("noto", size=9)
        self.set_xy(15, y)
        self.multi_cell(85, 5, left)
        self.set_xy(110, y)
        self.multi_cell(85, 5, right)


def _supplier_lines(s: Supplier) -> list[str]:
    vat = "Платник ПДВ" if s.vat_payer else "Не є платником ПДВ"
    return [s.name, f"ЄДРПОУ {s.edrpou}, {vat}", f"IBAN {s.iban}", s.address]


def _buyer_lines(c: Company) -> list[str]:
    return [c.name, f"ЄДРПОУ {c.edrpou}, Платник ПДВ", f"IBAN {c.iban}"]


def _contract_ref(s: Supplier, version: int) -> str:
    ref = f"Договір поставки № {s.contract.number} від {s.contract.date_v1:%d.%m.%Y}"
    if version == 2:
        ref += f" (редакція від {s.contract.date_v2:%d.%m.%Y})"
    return ref


# ---------- видаткова накладна ----------


def render_invoice(
    inv: Invoice,
    s: Supplier,
    company: Company,
    location_name: str,
    location_address: str,
    path: Path,
) -> None:
    # Повторно надіслана накладна — той самий документ, але інший файл (вивантажений пізніше)
    created = inv.date + timedelta(days=7) if inv.duplicate_of else inv.date
    pdf = DocPDF(created)
    pdf.accent_bar(ACCENTS.get(s.code, (80, 80, 80)), s.name, "")
    pdf.text_line(f"ВИДАТКОВА НАКЛАДНА № {inv.number}", size=14, bold=True, align="C", h=7)
    pdf.text_line(f"від {long_date(inv.date)}", size=10, align="C")
    pdf.ln(4)
    pdf.party("Постачальник:", _supplier_lines(s))
    pdf.party("Покупець:", _buyer_lines(company))
    pdf.party("Доставка:", [f"{location_name}, {location_address}"])
    pdf.party("Підстава:", [_contract_ref(s, inv.contract_version)])
    pdf.ln(2)

    pdf.set_font("noto", size=8.5)
    pdf.set_draw_color(150, 150, 150)
    heading = FontFace(emphasis="BOLD", fill_color=(235, 235, 235))
    with pdf.table(
        col_widths=(7, 70, 14, 14, 20, 22),
        text_align=("CENTER", "LEFT", "CENTER", "RIGHT", "RIGHT", "RIGHT"),
        headings_style=heading,
        line_height=5.5,
    ) as table:
        row = table.row()
        for h in ("№", "Найменування товару", "Од.", "Кількість", "Ціна без ПДВ", "Сума без ПДВ"):
            row.cell(h)
        for n, ln in enumerate(inv.lines, start=1):
            row = table.row()
            qty = "" if ln.kind == "discount" else fmt_qty(ln.qty)
            price = "" if ln.kind == "discount" else fmt_money(ln.price)
            for value in (str(n), ln.name, ln.unit, qty, price, fmt_money(ln.amount)):
                row.cell(value)

    pdf.ln(3)
    cur = company.currency_symbol
    if inv.vat_shown:
        totals = [
            ("Разом без ПДВ:", inv.subtotal),
            (f"ПДВ {fmt_qty(company.vat_rate)}%:", inv.vat),
            ("Всього з ПДВ:", inv.total),
        ]
    else:
        totals = [("Всього (без ПДВ):", inv.total)]
    for label, value in totals:
        pdf.set_font("noto", style="b" if label.startswith("Всього") else "", size=9.5)
        pdf.cell(150, 6, label, align="R")
        pdf.cell(0, 6, f"{fmt_money(value)} {cur}", align="R", new_x="LMARGIN", new_y="NEXT")

    terms = s.terms(inv.contract_version)
    pdf.ln(2)
    pdf.set_text_color(*GREY)
    pdf.text_line(
        f"Оплата протягом {terms.payment_days} банківських днів з дати поставки згідно з договором.",
        size=8,
    )
    pdf.set_text_color(0, 0, 0)
    pdf.signatures(
        f"Від постачальника:\n____________ / {s.director} /",
        "Отримав(ла):\n____________ / ______________ /",
    )
    pdf.output(str(path))


# ---------- договір поставки ----------


def render_contract(contract: Contract, company: Company, path: Path) -> None:
    s = contract.supplier
    doc_date = s.contract.date_v2 if contract.version == 2 else s.contract.date_v1
    pdf = DocPDF(doc_date)
    pdf.accent_bar(ACCENTS.get(s.code, (80, 80, 80)), s.name, "")
    pdf.text_line(f"ДОГОВІР ПОСТАВКИ № {s.contract.number}", size=14, bold=True, align="C", h=7)
    if contract.version == 2:
        pdf.text_line(
            f"Редакція від {s.contract.date_v2:%d.%m.%Y}, чинна з {s.contract.effective_v2:%d.%m.%Y}",
            size=9.5,
            align="C",
        )
    pdf.ln(2)
    pdf.set_font("noto", size=9.5)
    pdf.cell(90, 6, f"м. {company.city}")
    pdf.cell(0, 6, long_date(s.contract.date_v1), align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)
    pdf.text_line(
        f"{s.name} (далі — Постачальник) та {company.name} (далі — Покупець), в особі уповноважених "
        f"представників, разом — Сторони, уклали цей Договір про таке:",
        size=9.5,
    )
    for section in contract.sections:
        pdf.ln(2)
        pdf.text_line(f"{section.number}. {section.title.upper()}", size=10, bold=True)
        for clause in section.clauses:
            pdf.text_line(f"{clause.number}. {clause.text}", size=9.5)

    pdf.ln(3)
    if pdf.get_y() + 60 > pdf.h - pdf.b_margin:  # заголовок не відриваємо від підписів
        pdf.add_page()
    pdf.text_line("РЕКВІЗИТИ ТА ПІДПИСИ СТОРІН", size=10, bold=True)
    pdf.signatures(
        "ПОСТАЧАЛЬНИК\n" + "\n".join(_supplier_lines(s)) + f"\n\n____________ / {s.director} /",
        "ПОКУПЕЦЬ\n" + "\n".join(_buyer_lines(company)) + f"\n\n____________ / {company.director} /",
    )

    pdf.add_page()
    pdf.text_line(f"Додаток 1 до Договору поставки № {s.contract.number}", size=9, align="R")
    if contract.version == 2:
        pdf.text_line(f"(редакція від {s.contract.date_v2:%d.%m.%Y})", size=9, align="R")
    pdf.ln(2)
    pdf.text_line("СПЕЦИФІКАЦІЯ", size=13, bold=True, align="C", h=7)
    pdf.ln(2)
    if not s.vat_payer:
        price_label = "Ціна, грн (без ПДВ)"
    elif contract.terms.prices_include_vat:
        price_label = "Ціна, грн з ПДВ"
    else:
        price_label = "Ціна, грн без ПДВ"
    pdf.set_font("noto", size=9)
    with pdf.table(
        col_widths=(8, 92, 18, 30),
        text_align=("CENTER", "LEFT", "CENTER", "RIGHT"),
        headings_style=FontFace(emphasis="BOLD", fill_color=(235, 235, 235)),
        line_height=6,
    ) as table:
        row = table.row()
        for h in ("№", "Найменування товару", "Од.", price_label):
            row.cell(h)
        for n, item in enumerate(contract.spec, start=1):
            row = table.row()
            for value in (str(n), item.name, item.unit, fmt_money(item.price)):
                row.cell(value)
    pdf.signatures(
        f"Постачальник: ____________ / {s.director} /",
        f"Покупець: ____________ / {company.director} /",
    )
    pdf.output(str(path))


# ---------- акт про розбіжності ----------


def render_act(act: Act, s: Supplier, company: Company, location_name: str, path: Path) -> None:
    pdf = DocPDF(act.date)
    pdf.accent_bar((90, 90, 90), company.name, "")
    pdf.text_line(f"АКТ № {act.number}", size=14, bold=True, align="C", h=7)
    pdf.text_line("про розбіжності при прийманні товару", size=11, bold=True, align="C")
    pdf.text_line(f"від {long_date(act.date)}", size=10, align="C")
    pdf.ln(4)
    pdf.party("Об'єкт:", [location_name])
    pdf.party("Постачальник:", [s.name])
    pdf.party("Накладна:", [f"№ {act.invoice_number} від {act.date:%d.%m.%Y}"])
    pdf.ln(2)
    pdf.text_line("Під час приймання товару за кількістю та асортиментом виявлено такі розбіжності:", size=9.5)
    pdf.ln(2)
    pdf.set_font("noto", size=8.5)
    with pdf.table(
        col_widths=(7, 50, 12, 20, 18, 25, 48),
        text_align=("CENTER", "LEFT", "CENTER", "RIGHT", "RIGHT", "RIGHT", "LEFT"),
        headings_style=FontFace(emphasis="BOLD", fill_color=(235, 235, 235)),
        line_height=5.5,
    ) as table:
        row = table.row()
        for h in (
            "№",
            "Найменування",
            "Од.",
            "За накладною",
            "Фактично",
            "Розбіжність",
            "Примітка",
        ):
            row.cell(h)
        for n, ln in enumerate(act.lines, start=1):
            row = table.row()
            diff: Decimal = ln.actual_qty - ln.invoiced_qty
            for value in (
                str(n),
                ln.name,
                ln.unit,
                fmt_qty(ln.invoiced_qty),
                fmt_qty(ln.actual_qty),
                ("+" if diff > 0 else "") + fmt_qty(diff),
                ln.note,
            ):
                row.cell(value)
    pdf.ln(3)
    pdf.text_line("Акт складено у двох примірниках у присутності водія-експедитора Постачальника.", size=9.5)
    pdf.signatures(
        "Від Покупця (комірник):\n____________ / ______________ /",
        "Водій-експедитор Постачальника:\n____________ / ______________ /",
    )
    pdf.output(str(path))


# ---------- повідомлення про зміну цін ----------


def render_price_notice(
    notice: PriceNotice,
    s: Supplier,
    company: Company,
    product_name: str,
    old_price: Decimal,
    clause_number: str,
    path: Path,
) -> None:
    pdf = DocPDF(notice.date)
    pdf.accent_bar(ACCENTS.get(s.code, (80, 80, 80)), s.name, "")
    pdf.text_line(f"Вих. № {notice.date:%m%d}/1 від {notice.date:%d.%m.%Y}", size=9)
    pdf.text_line(f"{company.name}\nДиректору {company.director}", size=10, align="R")
    pdf.ln(6)
    pdf.text_line("ПОВІДОМЛЕННЯ ПРО ЗМІНУ ЦІН", size=13, bold=True, align="C", h=7)
    pdf.ln(4)
    pdf.text_line(
        f"Відповідно до п. {clause_number} Договору поставки № {s.contract.number} (редакція від "
        f"{s.contract.date_v2:%d.%m.%Y}) повідомляємо, що з {notice.effective:%d.%m.%Y} ціна на товар "
        f"«{product_name}» становитиме {fmt_money(notice.new_price)} {company.currency_symbol} без ПДВ "
        f"(попередня ціна {fmt_money(old_price)} {company.currency_symbol} без ПДВ).",
        size=10,
        h=6,
    )
    if notice.reason:
        pdf.ln(2)
        pdf.text_line(notice.reason, size=10, h=6)
    pdf.signatures(f"Директор {s.name}\n____________ / {s.director} /", "")
    pdf.output(str(path))
