"""Pure Python standard-library PDF 1.4 generator for financial reports.

Produces clean, readable A4 PDF reports with zero third-party PDF libraries.
Uses built-in Helvetica / Helvetica-Bold fonts (WinAnsi encoding), so rupee
amounts are written using the standard ASCII prefix 'Rs.'.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Sequence


def _pdf_escape(text: str) -> str:
    """Escape text for a PDF literal string using WinAnsi-safe ASCII characters."""
    safe = (
        str(text or "")
        .replace("\u20b9", "Rs.")
        .replace("\u2013", "-")
        .replace("\u2014", "-")
        .replace("\u2018", "'")
        .replace("\u2019", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
    )
    safe = safe.encode("ascii", errors="replace").decode("ascii")
    return safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _truncate(text: str, max_len: int) -> str:
    cleaned = " ".join(str(text or "").split())
    if len(cleaned) <= max_len:
        return cleaned
    return cleaned[: max(0, max_len - 3)] + "..."


class _PdfCanvas:
    """Minimal multi-page A4 canvas (595 x 842 pt) writing raw PDF operators."""

    WIDTH = 595.0
    HEIGHT = 842.0
    MARGIN = 40.0

    def __init__(self) -> None:
        self.pages: list[list[str]] = []
        self.commands: list[str] = []
        self.new_page()

    def new_page(self) -> None:
        if self.commands:
            self.pages.append(self.commands)
        self.commands = []

    def rect(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        fill_rgb: tuple[float, float, float] | None = None,
        stroke_rgb: tuple[float, float, float] | None = None,
        line_width: float = 0.5,
    ) -> None:
        if fill_rgb is not None:
            self.commands.append(
                f"{fill_rgb[0]:.3f} {fill_rgb[1]:.3f} {fill_rgb[2]:.3f} rg"
            )
        if stroke_rgb is not None:
            self.commands.append(f"{line_width:.2f} w")
            self.commands.append(
                f"{stroke_rgb[0]:.3f} {stroke_rgb[1]:.3f} {stroke_rgb[2]:.3f} RG"
            )
        op = "B" if (fill_rgb and stroke_rgb) else ("f" if fill_rgb else "S")
        self.commands.append(f"{x:.2f} {y:.2f} {w:.2f} {h:.2f} re {op}")

    def line(
        self,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        rgb: tuple[float, float, float] = (0.82, 0.86, 0.90),
        line_width: float = 0.6,
    ) -> None:
        self.commands.append(f"{line_width:.2f} w")
        self.commands.append(f"{rgb[0]:.3f} {rgb[1]:.3f} {rgb[2]:.3f} RG")
        self.commands.append(f"{x1:.2f} {y1:.2f} m {x2:.2f} {y2:.2f} l S")

    def text(
        self,
        x: float,
        y: float,
        value: str,
        size: float = 10,
        bold: bool = False,
        rgb: tuple[float, float, float] = (0.06, 0.16, 0.26),
    ) -> None:
        font = "F2" if bold else "F1"
        escaped = _pdf_escape(value)
        self.commands.append("BT")
        self.commands.append(f"{rgb[0]:.3f} {rgb[1]:.3f} {rgb[2]:.3f} rg")
        self.commands.append(f"/{font} {size:.1f} Tf")
        self.commands.append(f"1 0 0 1 {x:.2f} {y:.2f} Tm")
        self.commands.append(f"({escaped}) Tj")
        self.commands.append("ET")

    def text_right(
        self,
        right_x: float,
        y: float,
        value: str,
        size: float = 10,
        bold: bool = False,
        rgb: tuple[float, float, float] = (0.06, 0.16, 0.26),
    ) -> None:
        # Helvetica average glyph width approximation for right alignment.
        avg_w = size * (0.54 if bold else 0.50)
        est_w = len(str(value)) * avg_w
        self.text(max(self.MARGIN, right_x - est_w), y, value, size, bold, rgb)

    def finalize(self) -> bytes:
        if self.commands:
            self.pages.append(self.commands)

        objects: list[bytes] = []

        def add_obj(body: bytes) -> int:
            objects.append(body)
            return len(objects)

        font_regular = add_obj(
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"
        )
        font_bold = add_obj(
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>"
        )

        pages_id = add_obj(b"")  # placeholder
        page_ids: list[int] = []
        total_pages = len(self.pages)

        for idx, page_cmds in enumerate(self.pages, start=1):
            footer_cmds = [
                "BT",
                "0.392 0.455 0.545 rg",
                "/F1 8.0 Tf",
                f"1 0 0 1 {self.MARGIN:.2f} 24.00 Tm",
                f"({_pdf_escape(f'Student Expense Tracker  |  Don Bosco Institute of Technology, Bengaluru  |  Page {idx} of {total_pages}')}) Tj",
                "ET",
            ]
            stream_data = ("\n".join(page_cmds + footer_cmds)).encode("latin-1", errors="replace")
            content_obj = (
                f"<< /Length {len(stream_data)} >>\nstream\n".encode("ascii")
                + stream_data
                + b"\nendstream"
            )
            content_id = add_obj(content_obj)
            page_obj = (
                f"<< /Type /Page /Parent {pages_id} 0 R "
                f"/MediaBox [0 0 {int(self.WIDTH)} {int(self.HEIGHT)}] "
                f"/Resources << /Font << /F1 {font_regular} 0 R /F2 {font_bold} 0 R >> >> "
                f"/Contents {content_id} 0 R >>"
            ).encode("ascii")
            page_ids.append(add_obj(page_obj))

        kids = " ".join(f"{pid} 0 R" for pid in page_ids)
        objects[pages_id - 1] = (
            f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode("ascii")
        )
        catalog_id = add_obj(f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode("ascii"))

        out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets = [0]
        for obj_num, body in enumerate(objects, start=1):
            offsets.append(len(out))
            out.extend(f"{obj_num} 0 obj\n".encode("ascii"))
            out.extend(body)
            out.extend(b"\nendobj\n")

        xref_pos = len(out)
        out.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
        out.extend(b"0000000000 65535 f \n")
        for off in offsets[1:]:
            out.extend(f"{off:010d} 00000 n \n".encode("ascii"))

        out.extend(
            (
                f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R >>\n"
                f"startxref\n{xref_pos}\n%%EOF\n"
            ).encode("ascii")
        )
        return bytes(out)


NAVY = (0.063, 0.165, 0.263)
EMERALD = (0.086, 0.522, 0.420)
SLATE = (0.392, 0.455, 0.545)
RED = (0.863, 0.208, 0.271)
BG_SOFT = (0.957, 0.969, 0.980)
WHITE = (1.0, 1.0, 1.0)
BORDER = (0.855, 0.886, 0.922)


def generate_monthly_pdf(
    user_name: str,
    month_label: str,
    summary: dict[str, Any],
    category_rows: Sequence[dict[str, Any]],
    transactions: Sequence[dict[str, Any]],
    format_money,
) -> bytes:
    """Build an A4 monthly expense & budget report as raw PDF bytes."""
    pdf = _PdfCanvas()
    margin = _PdfCanvas.MARGIN
    content_w = _PdfCanvas.WIDTH - (2 * margin)

    # Top header band
    pdf.rect(0, 756, _PdfCanvas.WIDTH, 86, fill_rgb=NAVY)
    pdf.rect(0, 752, _PdfCanvas.WIDTH, 4, fill_rgb=EMERALD)
    pdf.text(margin, 804, "Student Expense Tracker", size=18, bold=True, rgb=WHITE)
    pdf.text(
        margin,
        782,
        f"Monthly Financial Report - {month_label}",
        size=11,
        bold=False,
        rgb=(0.82, 0.88, 0.93),
    )
    generated_on = datetime.now().strftime("%d-%m-%Y %I:%M %p")
    pdf.text_right(
        _PdfCanvas.WIDTH - margin,
        804,
        f"Student: {_truncate(user_name, 26)}",
        size=9.5,
        bold=True,
        rgb=WHITE,
    )
    pdf.text_right(
        _PdfCanvas.WIDTH - margin,
        782,
        f"Generated: {generated_on}",
        size=8.5,
        bold=False,
        rgb=(0.82, 0.88, 0.93),
    )

    y = 724.0

    # Summary KPI cards (4 across)
    pdf.text(margin, y, "Financial Summary", size=12, bold=True, rgb=NAVY)
    y -= 58
    gap = 10.0
    card_w = (content_w - gap * 3) / 4.0
    cards = [
        ("TOTAL INCOME", format_money(summary["income_paise"]), EMERALD),
        ("TOTAL EXPENSES", format_money(summary["expense_paise"]), RED),
        ("NET BALANCE", format_money(summary["balance_paise"]), NAVY),
        (
            "MONTHLY BUDGET",
            format_money(summary["budget_paise"]) if summary["budget_paise"] > 0 else "Not set",
            NAVY,
        ),
    ]
    for idx, (label, value, color) in enumerate(cards):
        cx = margin + idx * (card_w + gap)
        pdf.rect(cx, y, card_w, 48, fill_rgb=BG_SOFT, stroke_rgb=BORDER)
        pdf.text(cx + 9, y + 31, label, size=7.2, bold=True, rgb=SLATE)
        pdf.text(cx + 9, y + 12, value.replace("\u20b9", "Rs."), size=11.0, bold=True, rgb=color)

    y -= 26
    budget_note = f"Budget Status: {summary['budget_status']}"
    if summary["budget_paise"] > 0:
        budget_note += (
            f"  |  Used: {summary['budget_percent']:.1f}%"
            f"  |  Remaining: {format_money(summary['remaining_budget_paise']).replace(chr(0x20B9), 'Rs.')}"
        )
    pdf.text(margin, y, budget_note, size=9.0, bold=False, rgb=SLATE)

    # Category summary table
    y -= 28
    pdf.text(margin, y, "Category-wise Expense Breakdown", size=12, bold=True, rgb=NAVY)
    y -= 10
    pdf.rect(margin, y - 16, content_w, 20, fill_rgb=NAVY)
    pdf.text(margin + 8, y - 10, "Category", size=8.5, bold=True, rgb=WHITE)
    pdf.text(margin + 235, y - 10, "Transactions", size=8.5, bold=True, rgb=WHITE)
    pdf.text(margin + 330, y - 10, "Share", size=8.5, bold=True, rgb=WHITE)
    pdf.text_right(_PdfCanvas.WIDTH - margin - 8, y - 10, "Amount", size=8.5, bold=True, rgb=WHITE)
    y -= 18

    if not category_rows:
        y -= 18
        pdf.text(margin + 8, y, "No expense records for this month.", size=9.0, rgb=SLATE)
        y -= 8
    else:
        for idx, row in enumerate(category_rows):
            if y < 90:
                pdf.new_page()
                y = 790
            if idx % 2 == 1:
                pdf.rect(margin, y - 16, content_w, 18, fill_rgb=BG_SOFT)
            pdf.text(margin + 8, y - 11, _truncate(row["category_name"], 32), size=8.5, rgb=NAVY)
            pdf.text(margin + 245, y - 11, str(row["txn_count"]), size=8.5, rgb=SLATE)
            pdf.text(margin + 330, y - 11, f"{row['percent']:.1f}%", size=8.5, rgb=SLATE)
            pdf.text_right(
                _PdfCanvas.WIDTH - margin - 8,
                y - 11,
                format_money(row["total_paise"]).replace("\u20b9", "Rs."),
                size=8.5,
                bold=True,
                rgb=NAVY,
            )
            pdf.line(margin, y - 16, _PdfCanvas.WIDTH - margin, y - 16)
            y -= 18

    # Transactions table
    y -= 26
    if y < 140:
        pdf.new_page()
        y = 790

    def draw_txn_header(cur_y: float) -> float:
        pdf.text(margin, cur_y, "Transaction Ledger", size=12, bold=True, rgb=NAVY)
        cur_y -= 10
        pdf.rect(margin, cur_y - 16, content_w, 20, fill_rgb=NAVY)
        pdf.text(margin + 6, cur_y - 10, "Date", size=8.2, bold=True, rgb=WHITE)
        pdf.text(margin + 72, cur_y - 10, "Title", size=8.2, bold=True, rgb=WHITE)
        pdf.text(margin + 248, cur_y - 10, "Category", size=8.2, bold=True, rgb=WHITE)
        pdf.text(margin + 344, cur_y - 10, "Method", size=8.2, bold=True, rgb=WHITE)
        pdf.text(margin + 412, cur_y - 10, "Type", size=8.2, bold=True, rgb=WHITE)
        pdf.text_right(
            _PdfCanvas.WIDTH - margin - 6, cur_y - 10, "Amount", size=8.2, bold=True, rgb=WHITE
        )
        return cur_y - 18

    y = draw_txn_header(y)
    if not transactions:
        y -= 18
        pdf.text(margin + 6, y, "No transactions recorded for this period.", size=9.0, rgb=SLATE)
    else:
        for idx, t in enumerate(transactions):
            if y < 65:
                pdf.new_page()
                y = draw_txn_header(790)
            if idx % 2 == 1:
                pdf.rect(margin, y - 15, content_w, 17, fill_rgb=BG_SOFT)
            date_disp = t["txn_date"]
            if len(date_disp) == 10:
                date_disp = f"{date_disp[8:10]}-{date_disp[5:7]}-{date_disp[0:4]}"
            amt_color = EMERALD if t["kind"] == "income" else RED
            sign = "+" if t["kind"] == "income" else "-"
            amt_str = f"{sign}{format_money(t['amount_paise']).replace(chr(0x20B9), 'Rs.')}"
            pdf.text(margin + 6, y - 10, date_disp, size=8.0, rgb=SLATE)
            pdf.text(margin + 72, y - 10, _truncate(t["title"], 28), size=8.0, rgb=NAVY)
            pdf.text(margin + 248, y - 10, _truncate(t["category_name"], 15), size=8.0, rgb=SLATE)
            pdf.text(margin + 344, y - 10, _truncate(t["payment_method"], 11), size=8.0, rgb=SLATE)
            pdf.text(margin + 412, y - 10, t["kind"].title(), size=8.0, rgb=amt_color)
            pdf.text_right(
                _PdfCanvas.WIDTH - margin - 6, y - 10, amt_str, size=8.0, bold=True, rgb=amt_color
            )
            pdf.line(margin, y - 15, _PdfCanvas.WIDTH - margin, y - 15)
            y -= 17

    return pdf.finalize()
