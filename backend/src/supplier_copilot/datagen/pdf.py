"""PDF-документи: видаткова накладна, договір поставки, акт про розбіжності, повідомлення про зміну цін."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from fpdf import FPDF
from fpdf.fonts import FontFace

from supplier_copilot.datagen.contracts import Contract
from supplier_copilot.datagen.models import Act, Company, Invoice, PriceNotice, Supplier
from supplier_copilot.datagen.money import money, vat_of
from supplier_copilot.lang import Lang, get_lang

FONTS = Path(__file__).parent / "fonts"
GREY = (110, 110, 110)


class DocPDF(FPDF):
    """Спільна основа: шрифт із кирилицею, номер сторінки внизу, фіксована дата файлу."""

    def __init__(self, doc_date: date, lang: Lang):
        super().__init__(format="A4")
        self.pack = lang  # не «lang»: це ім'я вже зайняте в FPDF (мова документа)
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
        self.cell(0, 5, self.pack.t("doc.page", n=self.page_no()), align="C")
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


def _supplier_lines(s: Supplier, L: Lang) -> list[str]:
    vat = L.t("doc.vat_payer") if s.vat_payer else L.t("doc.not_vat_payer")
    return [s.name, L.t("doc.registration", code=s.edrpou, vat=vat), L.t("doc.iban", iban=s.iban), s.address]


def _buyer_lines(c: Company, L: Lang) -> list[str]:
    return [c.name, L.t("doc.registration", code=c.edrpou, vat=L.t("doc.vat_payer")), L.t("doc.iban", iban=c.iban)]


def _contract_ref(s: Supplier, version: int, L: Lang) -> str:
    ref = L.t("doc.contract_ref", number=s.contract.number, date=L.short_date(s.contract.date_v1))
    if version == 2:
        ref += L.t("doc.contract_ref_redaction", date=L.short_date(s.contract.date_v2))
    return ref


def vat_breakdown(lines: list) -> dict[Decimal, Decimal]:
    """База оподаткування за кожною ставкою: {ставка: сума рядків без ПДВ}."""
    bases: dict[Decimal, Decimal] = {}
    for ln in lines:
        bases[ln.vat_rate] = bases.get(ln.vat_rate, Decimal(0)) + ln.amount
    return dict(sorted(bases.items()))


# ---------- видаткова накладна ----------


def render_invoice(
    inv: Invoice,
    s: Supplier,
    company: Company,
    location_name: str,
    location_address: str,
    path: Path,
) -> None:
    L = get_lang(company.language)
    # Повторно надіслана накладна — той самий документ, але інший файл (вивантажений пізніше)
    created = inv.date + timedelta(days=7) if inv.duplicate_of else inv.date
    pdf = DocPDF(created, L)
    pdf.accent_bar(s.accent, s.name, "")
    pdf.text_line(L.t("invoice.title", number=inv.number), size=14, bold=True, align="C", h=7)
    pdf.text_line(L.t("invoice.date", date=L.long_date(inv.date)), size=10, align="C")
    pdf.ln(4)
    pdf.party(L.t("invoice.supplier"), _supplier_lines(s, L))
    pdf.party(L.t("invoice.buyer"), _buyer_lines(company, L))
    pdf.party(L.t("invoice.delivery_to"), [f"{location_name}, {location_address}"])
    pdf.party(L.t("invoice.basis"), [_contract_ref(s, inv.contract_version, L)])
    pdf.ln(2)

    # Різні ставки ПДВ (наприклад, Ірландія): колонка ставки в кожному рядку
    by_line = company.vat_by_line and inv.vat_shown
    columns = list(L.raw("invoice.columns"))
    widths: tuple[float, ...] = (7, 70, 14, 14, 20, 22)
    align = ("CENTER", "LEFT", "CENTER", "RIGHT", "RIGHT", "RIGHT")
    if by_line:
        columns.insert(5, L.t("invoice.rate_column"))
        widths = (7, 62, 13, 13, 19, 11, 22)
        align = ("CENTER", "LEFT", "CENTER", "RIGHT", "RIGHT", "RIGHT", "RIGHT")

    pdf.set_font("noto", size=8.5)
    pdf.set_draw_color(150, 150, 150)
    heading = FontFace(emphasis="BOLD", fill_color=(235, 235, 235))
    with pdf.table(col_widths=widths, text_align=align, headings_style=heading, line_height=5.5) as table:
        row = table.row()
        for h in columns:
            row.cell(h)
        for n, ln in enumerate(inv.lines, start=1):
            row = table.row()
            qty = "" if ln.kind == "discount" else L.qty(ln.qty)
            price = "" if ln.kind == "discount" else L.money(ln.price)
            values = [str(n), ln.name, ln.unit, qty, price, L.money(ln.amount)]
            if by_line:
                values.insert(5, L.rate(ln.vat_rate))
            for value in values:
                row.cell(value)

    pdf.ln(3)
    cur = company.currency_symbol
    if inv.vat_shown:
        totals = [(L.t("invoice.subtotal"), inv.subtotal, False)]
        if by_line:
            for rate, base in vat_breakdown(inv.lines).items():
                totals.append((L.t("invoice.vat", rate=L.rate(rate)), vat_of(money(base), rate), False))
        else:
            totals.append((L.t("invoice.vat", rate=L.rate(company.vat_rate)), inv.vat, False))
        totals.append((L.t("invoice.total_with_vat"), inv.total, True))
    else:
        totals = [(L.t("invoice.total_without_vat"), inv.total, True)]
    for label, value, bold in totals:
        pdf.set_font("noto", style="b" if bold else "", size=9.5)
        pdf.cell(150, 6, label, align="R")
        pdf.cell(0, 6, L.cur(value, cur), align="R", new_x="LMARGIN", new_y="NEXT")

    terms = s.terms(inv.contract_version)
    pdf.ln(2)
    pdf.set_text_color(*GREY)
    pdf.text_line(L.t("invoice.payment", n=terms.payment_days), size=8)
    pdf.set_text_color(0, 0, 0)
    pdf.signatures(L.t("invoice.sign_supplier", director=s.director), L.t("invoice.sign_receiver"))
    pdf.output(str(path))


# ---------- договір поставки ----------


def render_contract(contract: Contract, company: Company, path: Path) -> None:
    L = get_lang(company.language)
    s = contract.supplier
    doc_date = s.contract.date_v2 if contract.version == 2 else s.contract.date_v1
    pdf = DocPDF(doc_date, L)
    pdf.accent_bar(s.accent, s.name, "")
    pdf.text_line(L.t("contract.title", number=s.contract.number), size=14, bold=True, align="C", h=7)
    if contract.version == 2:
        pdf.text_line(
            L.t(
                "contract.redaction",
                date=L.short_date(s.contract.date_v2),
                effective=L.short_date(s.contract.effective_v2),
            ),
            size=9.5,
            align="C",
        )
    pdf.ln(2)
    pdf.set_font("noto", size=9.5)
    pdf.cell(90, 6, L.t("contract.city", city=company.city))
    pdf.cell(0, 6, L.long_date(s.contract.date_v1), align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)
    pdf.text_line(L.t("contract.preamble", supplier=s.name, buyer=company.name), size=9.5)
    for section in contract.sections:
        pdf.ln(2)
        pdf.text_line(f"{section.number}. {section.title.upper()}", size=10, bold=True)
        for clause in section.clauses:
            pdf.text_line(f"{clause.number}. {clause.text}", size=9.5)

    pdf.ln(3)
    if pdf.get_y() + 60 > pdf.h - pdf.b_margin:  # заголовок не відриваємо від підписів
        pdf.add_page()
    pdf.text_line(L.t("contract.requisites"), size=10, bold=True)
    pdf.signatures(
        L.t("contract.supplier_caps") + "\n" + "\n".join(_supplier_lines(s, L)) + f"\n\n____________ / {s.director} /",
        L.t("contract.buyer_caps")
        + "\n"
        + "\n".join(_buyer_lines(company, L))
        + f"\n\n____________ / {company.director} /",
    )

    pdf.add_page()
    pdf.text_line(L.t("contract.annex_title", number=s.contract.number), size=9, align="R")
    if contract.version == 2:
        pdf.text_line(L.t("contract.annex_redaction", date=L.short_date(s.contract.date_v2)), size=9, align="R")
    pdf.ln(2)
    pdf.text_line(L.t("contract.spec_title"), size=13, bold=True, align="C", h=7)
    pdf.ln(2)
    cur = company.currency_symbol
    if not s.vat_payer:
        price_label = L.t("contract.price_non_payer", cur=cur)
    elif contract.terms.prices_include_vat:
        price_label = L.t("contract.price_with_vat", cur=cur)
    else:
        price_label = L.t("contract.price_without_vat", cur=cur)
    by_line = company.vat_by_line and s.vat_payer
    columns = [*L.raw("contract.spec_columns"), price_label]
    widths: tuple[float, ...] = (8, 92, 18, 30)
    align = ("CENTER", "LEFT", "CENTER", "RIGHT")
    if by_line:
        columns.insert(3, L.t("invoice.rate_column"))
        widths = (8, 80, 16, 14, 30)
        align = ("CENTER", "LEFT", "CENTER", "RIGHT", "RIGHT")
    pdf.set_font("noto", size=9)
    with pdf.table(
        col_widths=widths,
        text_align=align,
        headings_style=FontFace(emphasis="BOLD", fill_color=(235, 235, 235)),
        line_height=6,
    ) as table:
        row = table.row()
        for h in columns:
            row.cell(h)
        for n, item in enumerate(contract.spec, start=1):
            row = table.row()
            values = [str(n), item.name, item.unit, L.money(item.price)]
            if by_line:
                values.insert(3, L.rate(item.vat_rate))
            for value in values:
                row.cell(value)
    pdf.signatures(
        L.t("contract.spec_sign_supplier", director=s.director),
        L.t("contract.spec_sign_buyer", director=company.director),
    )
    pdf.output(str(path))


# ---------- акт про розбіжності ----------


def render_act(act: Act, s: Supplier, company: Company, location_name: str, path: Path) -> None:
    L = get_lang(company.language)
    pdf = DocPDF(act.date, L)
    pdf.accent_bar((90, 90, 90), company.name, "")
    pdf.text_line(L.t("act.title", number=act.number), size=14, bold=True, align="C", h=7)
    pdf.text_line(L.t("act.subtitle"), size=11, bold=True, align="C")
    pdf.text_line(L.t("act.date", date=L.long_date(act.date)), size=10, align="C")
    pdf.ln(4)
    pdf.party(L.t("act.location"), [location_name])
    pdf.party(L.t("act.supplier"), [s.name])
    pdf.party(L.t("act.invoice"), [L.t("act.invoice_ref", number=act.invoice_number, date=L.short_date(act.date))])
    pdf.ln(2)
    pdf.text_line(L.t("act.intro"), size=9.5)
    pdf.ln(2)
    pdf.set_font("noto", size=8.5)
    with pdf.table(
        col_widths=(7, 50, 12, 20, 18, 25, 48),
        text_align=("CENTER", "LEFT", "CENTER", "RIGHT", "RIGHT", "RIGHT", "LEFT"),
        headings_style=FontFace(emphasis="BOLD", fill_color=(235, 235, 235)),
        line_height=5.5,
    ) as table:
        row = table.row()
        for h in L.raw("act.columns"):
            row.cell(h)
        for n, ln in enumerate(act.lines, start=1):
            row = table.row()
            diff: Decimal = ln.actual_qty - ln.invoiced_qty
            for value in (
                str(n),
                ln.name,
                ln.unit,
                L.qty(ln.invoiced_qty),
                L.qty(ln.actual_qty),
                ("+" if diff > 0 else "") + L.qty(diff),
                ln.note,
            ):
                row.cell(value)
    pdf.ln(3)
    pdf.text_line(L.t("act.footer"), size=9.5)
    pdf.signatures(L.t("act.sign_buyer"), L.t("act.sign_driver"))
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
    L = get_lang(company.language)
    pdf = DocPDF(notice.date, L)
    pdf.accent_bar(s.accent, s.name, "")
    pdf.text_line(L.t("notice.outgoing", code=f"{notice.date:%m%d}", date=L.short_date(notice.date)), size=9)
    pdf.text_line(L.t("notice.addressee", company=company.name, director=company.director), size=10, align="R")
    pdf.ln(6)
    pdf.text_line(L.t("notice.title"), size=13, bold=True, align="C", h=7)
    pdf.ln(4)
    pdf.text_line(
        L.t(
            "notice.body",
            clause=clause_number,
            number=s.contract.number,
            redaction=L.short_date(s.contract.date_v2),
            effective=L.short_date(notice.effective),
            product=product_name,
            new_price=L.money(notice.new_price),
            old_price=L.money(old_price),
            cur=company.currency_symbol,
        ),
        size=10,
        h=6,
    )
    if notice.reason:
        pdf.ln(2)
        pdf.text_line(notice.reason, size=10, h=6)
    pdf.signatures(L.t("notice.signature", supplier=s.name, director=s.director), "")
    pdf.output(str(path))
