"""Pembuat laporan transaksi berformat PDF tanpa dependensi tambahan.

Modul ini menulis berkas PDF 1.4 sederhana (teks, garis, dan kotak berwarna)
memakai font standar Helvetica sehingga tidak membutuhkan library PDF atau
berkas font. Server Render Free dibatasi 512 MB, jadi generator dibuat ringan
dan murni Python.
"""

from __future__ import annotations

import unicodedata
import zlib
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Iterable, Mapping, Sequence
from .time_utils import now_wib, to_wib

UNCATEGORIZED = "Belum dikategorikan"

PAGE_WIDTH = 595.28
PAGE_HEIGHT = 841.89
MARGIN = 40.0
CONTENT_WIDTH = PAGE_WIDTH - 2 * MARGIN
FOOTER_Y = 24.0
BOTTOM_LIMIT = 52.0

_MONTHS = (
    "Jan", "Feb", "Mar", "Apr", "Mei", "Jun",
    "Jul", "Agu", "Sep", "Okt", "Nov", "Des",
)
_SOURCE_LABELS = {
    "manual": "Manual",
    "voice": "Suara",
    "receipt": "Foto nota",
    "text": "Teks",
}

# Lebar glyph Helvetica (satuan 1/1000 em) untuk karakter ASCII 32–126.
_HELVETICA_WIDTHS = (
    278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278,
    556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 278, 278, 584, 584, 584, 556,
    1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778,
    667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556,
    333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556,
    556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584,
)
_HELVETICA_BOLD_WIDTHS = (
    278, 333, 474, 556, 556, 889, 722, 238, 333, 333, 389, 584, 278, 333, 278, 278,
    556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 333, 333, 584, 584, 584, 611,
    975, 722, 722, 722, 722, 667, 611, 778, 722, 278, 556, 722, 611, 833, 722, 778,
    667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 333, 278, 333, 584, 556,
    333, 556, 611, 556, 611, 556, 333, 611, 611, 278, 278, 556, 278, 889, 611, 611,
    611, 611, 389, 556, 333, 611, 556, 778, 556, 556, 500, 389, 280, 389, 584,
)

# Warna dalam RGB 0–1, mengikuti palet PWA CatatKas.
_COLOR_TEXT = (0.0, 0.255, 0.275)
_COLOR_MUTED = (0.392, 0.455, 0.467)
_COLOR_BORDER = (0.843, 0.890, 0.902)
_COLOR_HEADER_FILL = (0.894, 0.957, 0.953)
_COLOR_ZEBRA = (0.961, 0.980, 0.988)
_COLOR_INCOME = (0.004, 0.502, 0.463)
_COLOR_EXPENSE = (0.831, 0.322, 0.361)
_COLOR_ACCENT = (0.012, 0.749, 0.710)


def _to_pdf_bytes(text: str) -> bytes:
    """Ubah teks ke WinAnsi (cp1252); karakter di luar tabel diganti aman."""
    text = str(text).replace("−", "-").replace(" ", " ")
    result = bytearray()
    for char in text:
        try:
            result += char.encode("cp1252")
            continue
        except UnicodeEncodeError:
            pass
        # Buang aksen/emoji yang tidak didukung font standar.
        decomposed = unicodedata.normalize("NFKD", char)
        stripped = "".join(c for c in decomposed if not unicodedata.combining(c))
        try:
            result += stripped.encode("cp1252")
        except UnicodeEncodeError:
            continue
    return bytes(result)


def _escape(raw: bytes) -> bytes:
    return raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def text_width(text: str, size: float, *, bold: bool = False) -> float:
    """Lebar teks dalam point untuk font Helvetica/Helvetica-Bold."""
    widths = _HELVETICA_BOLD_WIDTHS if bold else _HELVETICA_WIDTHS
    total = 0
    for byte in _to_pdf_bytes(text):
        total += widths[byte - 32] if 32 <= byte <= 126 else 556
    return total * size / 1000


def fit_text(text: str, max_width: float, size: float, *, bold: bool = False) -> str:
    """Potong teks dengan elipsis agar muat pada lebar kolom."""
    text = " ".join(str(text).split())
    if text_width(text, size, bold=bold) <= max_width:
        return text
    ellipsis = "..."
    while text and text_width(text + ellipsis, size, bold=bold) > max_width:
        text = text[:-1]
    return (text.rstrip() + ellipsis) if text else ""


def format_rupiah(value: Any) -> str:
    amount = int(round(abs(float(value or 0))))
    return "Rp" + f"{amount:,}".replace(",", ".")


def format_date(value: Any) -> str:
    if isinstance(value, datetime):
        value = value.date()
    if isinstance(value, str):
        try:
            value = date.fromisoformat(value[:10])
        except ValueError:
            return value
    if not isinstance(value, date):
        return "-"
    return f"{value.day} {_MONTHS[value.month - 1]} {value.year}"


def category_label(value: Any) -> str:
    text = str(value or "").strip()
    return text or UNCATEGORIZED


def transaction_title(record: Mapping[str, Any]) -> str:
    """Judul transaksi, sama dengan judul pada daftar riwayat PWA."""
    receipt = record.get("receipt") or {}
    merchant = receipt.get("merchant_name") if isinstance(receipt, Mapping) else None
    if record.get("source") == "receipt" and merchant:
        return f"Belanja di {merchant}"
    if record.get("item_name"):
        title = str(record["item_name"])
        quantity = record.get("quantity")
        if quantity not in (None, ""):
            number = float(quantity)
            quantity_text = (
                str(int(number)) if number.is_integer() else f"{number:g}".replace(".", ",")
            )
            unit = str(record.get("unit") or "").strip()
            title = f"{title} ({quantity_text}{' ' + unit if unit else ''})"
        return title
    if record.get("transaction_type") == "income":
        return "Pemasukan umum"
    if record.get("transaction_type") == "expense":
        return "Pengeluaran umum"
    return "Transaksi"


def summarize(records: Iterable[Mapping[str, Any]]) -> dict[str, int]:
    income = expense = count = 0
    for record in records:
        amount = int(record.get("total_price") or 0)
        if record.get("transaction_type") == "income":
            income += amount
        elif record.get("transaction_type") == "expense":
            expense += amount
        count += 1
    return {"income": income, "expense": expense, "balance": income - expense, "count": count}


def summarize_categories(records: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str], dict[str, Any]] = {}
    for record in records:
        kind = record.get("transaction_type")
        if kind not in ("income", "expense"):
            continue
        label = category_label(record.get("category"))
        entry = grouped.setdefault(
            (kind, label),
            {"label": label, "transaction_type": kind, "total": 0, "count": 0},
        )
        entry["total"] += int(record.get("total_price") or 0)
        entry["count"] += 1
    return sorted(
        grouped.values(),
        key=lambda row: (row["transaction_type"] != "income", -row["total"], row["label"].lower()),
    )


@dataclass
class _Page:
    commands: list[bytes] = field(default_factory=list)

    def add(self, command: str | bytes) -> None:
        self.commands.append(command.encode("latin-1") if isinstance(command, str) else command)


class _PdfCanvas:
    """Kanvas minimal: koordinat y diukur dari atas halaman agar mudah dibaca."""

    def __init__(self) -> None:
        self.pages: list[_Page] = []
        self.page = self.new_page()

    def new_page(self) -> _Page:
        page = _Page()
        self.pages.append(page)
        self.page = page
        return page

    @staticmethod
    def _color(rgb: Sequence[float]) -> str:
        return " ".join(f"{component:.3f}" for component in rgb)

    def text(
        self,
        x: float,
        y: float,
        value: str,
        *,
        size: float = 9,
        bold: bool = False,
        color: Sequence[float] = _COLOR_TEXT,
        align: str = "left",
    ) -> None:
        if align == "right":
            x -= text_width(value, size, bold=bold)
        elif align == "center":
            x -= text_width(value, size, bold=bold) / 2
        font = "F2" if bold else "F1"
        baseline = PAGE_HEIGHT - y
        self.page.add(
            f"BT /{font} {size:.2f} Tf {self._color(color)} rg "
            f"{x:.2f} {baseline:.2f} Td ("
        )
        self.page.add(_escape(_to_pdf_bytes(value)))
        self.page.add(") Tj ET\n")

    def rect(
        self,
        x: float,
        y: float,
        width: float,
        height: float,
        *,
        fill: Sequence[float] | None = None,
        stroke: Sequence[float] | None = None,
    ) -> None:
        bottom = PAGE_HEIGHT - y - height
        parts = []
        if fill is not None:
            parts.append(f"{self._color(fill)} rg")
        if stroke is not None:
            parts.append(f"{self._color(stroke)} RG 0.6 w")
        operator = "B" if fill is not None and stroke is not None else ("f" if fill else "S")
        parts.append(f"{x:.2f} {bottom:.2f} {width:.2f} {height:.2f} re {operator}")
        self.page.add("q " + " ".join(parts) + " Q\n")

    def line(
        self,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        *,
        color: Sequence[float] = _COLOR_BORDER,
        width: float = 0.6,
    ) -> None:
        self.page.add(
            f"q {self._color(color)} RG {width:.2f} w "
            f"{x1:.2f} {PAGE_HEIGHT - y1:.2f} m {x2:.2f} {PAGE_HEIGHT - y2:.2f} l S Q\n"
        )

    def render(self) -> bytes:
        objects: list[bytes] = []

        def add_object(body: bytes) -> int:
            objects.append(body)
            return len(objects)

        catalog_id = add_object(b"")  # diisi setelah id halaman diketahui
        pages_id = add_object(b"")
        font_regular = add_object(
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica "
            b"/Encoding /WinAnsiEncoding >>"
        )
        font_bold = add_object(
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold "
            b"/Encoding /WinAnsiEncoding >>"
        )
        page_ids = []
        for page in self.pages:
            stream = zlib.compress(b"".join(page.commands))
            content_id = add_object(
                b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(stream)
                + stream
                + b"\nendstream"
            )
            page_ids.append(
                add_object(
                    (
                        f"<< /Type /Page /Parent {pages_id} 0 R "
                        f"/MediaBox [0 0 {PAGE_WIDTH:.2f} {PAGE_HEIGHT:.2f}] "
                        f"/Resources << /Font << /F1 {font_regular} 0 R "
                        f"/F2 {font_bold} 0 R >> >> /Contents {content_id} 0 R >>"
                    ).encode("ascii")
                )
            )
        kids = " ".join(f"{page_id} 0 R" for page_id in page_ids)
        objects[pages_id - 1] = (
            f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode("ascii")
        )
        objects[catalog_id - 1] = f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode("ascii")

        output = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets = []
        for index, body in enumerate(objects, start=1):
            offsets.append(len(output))
            output += f"{index} 0 obj\n".encode("ascii") + body + b"\nendobj\n"
        xref_offset = len(output)
        output += f"xref\n0 {len(objects) + 1}\n".encode("ascii")
        output += b"0000000000 65535 f \n"
        for offset in offsets:
            output += f"{offset:010d} 00000 n \n".encode("ascii")
        output += (
            f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R >>\n"
            f"startxref\n{xref_offset}\n%%EOF\n"
        ).encode("ascii")
        return bytes(output)


# Kolom tabel transaksi: (judul, lebar, perataan).
_TRANSACTION_COLUMNS = (
    ("No", 24, "right"),
    ("Tanggal", 62, "left"),
    ("Keterangan", 145, "left"),
    ("Kategori", 86, "left"),
    ("Sumber", 52, "left"),
    ("Pemasukan", 73, "right"),
    ("Pengeluaran", 73.28, "right"),
)
_CATEGORY_COLUMNS = (
    ("Kategori", 215, "left"),
    ("Jenis", 100, "left"),
    ("Jumlah", 80, "right"),
    ("Total", 120.28, "right"),
)
_ROW_HEIGHT = 17.0
_CELL_PADDING = 5.0


def _draw_table_header(canvas: _PdfCanvas, y: float, columns) -> float:
    canvas.rect(MARGIN, y, CONTENT_WIDTH, _ROW_HEIGHT, fill=_COLOR_HEADER_FILL)
    x = MARGIN
    for title, width, align in columns:
        anchor = x + width - _CELL_PADDING if align == "right" else x + _CELL_PADDING
        canvas.text(anchor, y + 11.5, title, size=8, bold=True, align=align)
        x += width
    return y + _ROW_HEIGHT


def _draw_row(
    canvas: _PdfCanvas,
    y: float,
    columns,
    values: Sequence[tuple[str, Sequence[float]]],
    *,
    zebra: bool,
) -> float:
    if zebra:
        canvas.rect(MARGIN, y, CONTENT_WIDTH, _ROW_HEIGHT, fill=_COLOR_ZEBRA)
    x = MARGIN
    for (title, width, align), (value, color) in zip(columns, values):
        text = fit_text(value, width - 2 * _CELL_PADDING, 8)
        anchor = x + width - _CELL_PADDING if align == "right" else x + _CELL_PADDING
        canvas.text(anchor, y + 11.5, text, size=8, color=color, align=align)
        x += width
    canvas.line(MARGIN, y + _ROW_HEIGHT, MARGIN + CONTENT_WIDTH, y + _ROW_HEIGHT)
    return y + _ROW_HEIGHT


def _section_title(canvas: _PdfCanvas, y: float, title: str) -> float:
    canvas.text(MARGIN, y + 11, title, size=11, bold=True)
    return y + 20


def build_transaction_report_pdf(
    records: Sequence[Mapping[str, Any]],
    *,
    period_label: str,
    start: date | None,
    end: date | None,
    category: str | None = None,
    account_email: str | None = None,
    generated_at: datetime | None = None,
) -> bytes:
    """Bangun laporan PDF dari transaksi yang sudah difilter.

    `records` dianggap sudah dibatasi pada periode dan kategori yang dipilih;
    fungsi ini hanya menyusun ringkasan dan tabel tanpa mengubah nilai transaksi.
    """
    generated_at = to_wib(generated_at) if generated_at else now_wib()
    ordered = sorted(
        records,
        key=lambda record: (
            str(record.get("date") or ""),
            str(record.get("created_at") or ""),
        ),
    )
    totals = summarize(ordered)
    categories = summarize_categories(ordered)

    canvas = _PdfCanvas()
    y = MARGIN

    # Kop laporan.
    canvas.rect(MARGIN, y, 4, 40, fill=_COLOR_ACCENT)
    canvas.text(MARGIN + 12, y + 15, "Laporan Transaksi", size=18, bold=True)
    canvas.text(MARGIN + 12, y + 33, "CatatKas - Pencatat Transaksi UMKM", size=9, color=_COLOR_MUTED)
    canvas.text(
        MARGIN + CONTENT_WIDTH,
        y + 15,
        f"Dibuat {format_date(generated_at)} {generated_at:%H:%M}",
        size=8,
        color=_COLOR_MUTED,
        align="right",
    )
    y += 56

    if start and end:
        range_text = f"{format_date(start)} s.d. {format_date(end)}"
        period_text = period_label if period_label else range_text
        if period_label and range_text not in period_label:
            period_text = f"{period_label} ({range_text})"
    else:
        period_text = period_label or "Semua transaksi"
    info_rows = [
        ("Periode", period_text),
        ("Kategori", category or "Semua kategori"),
    ]
    if account_email:
        info_rows.append(("Akun", account_email))
    for label, value in info_rows:
        canvas.text(MARGIN, y + 9, label, size=9, color=_COLOR_MUTED)
        canvas.text(MARGIN + 70, y + 9, fit_text(value, CONTENT_WIDTH - 70, 9, bold=True), size=9, bold=True)
        y += 15
    y += 10

    # Kartu ringkasan.
    card_gap = 10
    card_width = (CONTENT_WIDTH - 3 * card_gap) / 4
    balance = totals["balance"]
    cards = (
        ("Total pemasukan", format_rupiah(totals["income"]), _COLOR_INCOME),
        ("Total pengeluaran", format_rupiah(totals["expense"]), _COLOR_EXPENSE),
        ("Saldo", ("-" if balance < 0 else "") + format_rupiah(balance),
         _COLOR_EXPENSE if balance < 0 else _COLOR_TEXT),
        ("Jumlah transaksi", str(totals["count"]), _COLOR_TEXT),
    )
    for index, (label, value, color) in enumerate(cards):
        x = MARGIN + index * (card_width + card_gap)
        canvas.rect(x, y, card_width, 46, fill=_COLOR_ZEBRA, stroke=_COLOR_BORDER)
        canvas.text(x + 9, y + 15, label, size=8, color=_COLOR_MUTED)
        canvas.text(x + 9, y + 34, fit_text(value, card_width - 18, 12, bold=True), size=12, bold=True, color=color)
    y += 64

    def ensure_space(current_y: float, needed: float, columns=None) -> float:
        if current_y + needed <= PAGE_HEIGHT - BOTTOM_LIMIT:
            return current_y
        canvas.new_page()
        new_y = MARGIN
        if columns is not None:
            new_y = _draw_table_header(canvas, new_y, columns)
        return new_y

    # Ringkasan kategori.
    y = _section_title(canvas, y, "Ringkasan per kategori")
    if categories:
        y = _draw_table_header(canvas, y, _CATEGORY_COLUMNS)
        for index, row in enumerate(categories):
            y = ensure_space(y, _ROW_HEIGHT, _CATEGORY_COLUMNS)
            is_income = row["transaction_type"] == "income"
            color = _COLOR_INCOME if is_income else _COLOR_EXPENSE
            y = _draw_row(
                canvas,
                y,
                _CATEGORY_COLUMNS,
                (
                    (row["label"], _COLOR_TEXT),
                    ("Pemasukan" if is_income else "Pengeluaran", color),
                    (f"{row['count']} transaksi", _COLOR_TEXT),
                    (("+" if is_income else "-") + format_rupiah(row["total"]), color),
                ),
                zebra=index % 2 == 1,
            )
    else:
        canvas.text(MARGIN, y + 9, "Tidak ada transaksi pada periode ini.", size=9, color=_COLOR_MUTED)
        y += 16
    y += 20

    # Rincian transaksi.
    y = ensure_space(y, 20 + 2 * _ROW_HEIGHT)
    y = _section_title(canvas, y, "Rincian transaksi")
    if ordered:
        y = _draw_table_header(canvas, y, _TRANSACTION_COLUMNS)
        for index, record in enumerate(ordered, start=1):
            y = ensure_space(y, _ROW_HEIGHT, _TRANSACTION_COLUMNS)
            amount = format_rupiah(record.get("total_price"))
            is_income = record.get("transaction_type") == "income"
            y = _draw_row(
                canvas,
                y,
                _TRANSACTION_COLUMNS,
                (
                    (str(index), _COLOR_MUTED),
                    (format_date(record.get("date")), _COLOR_TEXT),
                    (transaction_title(record), _COLOR_TEXT),
                    (category_label(record.get("category")), _COLOR_TEXT),
                    (_SOURCE_LABELS.get(str(record.get("source")), "Teks"), _COLOR_TEXT),
                    (amount if is_income else "", _COLOR_INCOME),
                    ("" if is_income else amount, _COLOR_EXPENSE),
                ),
                zebra=index % 2 == 0,
            )
        # Baris total.
        y = ensure_space(y, _ROW_HEIGHT)
        canvas.rect(MARGIN, y, CONTENT_WIDTH, _ROW_HEIGHT, fill=_COLOR_HEADER_FILL)
        income_x = MARGIN + sum(column[1] for column in _TRANSACTION_COLUMNS[:6])
        canvas.text(MARGIN + _CELL_PADDING, y + 11.5, "Total", size=8, bold=True)
        canvas.text(
            income_x - _CELL_PADDING, y + 11.5, format_rupiah(totals["income"]),
            size=8, bold=True, color=_COLOR_INCOME, align="right",
        )
        canvas.text(
            MARGIN + CONTENT_WIDTH - _CELL_PADDING, y + 11.5, format_rupiah(totals["expense"]),
            size=8, bold=True, color=_COLOR_EXPENSE, align="right",
        )
    else:
        canvas.text(MARGIN, y + 9, "Tidak ada transaksi pada periode ini.", size=9, color=_COLOR_MUTED)

    # Footer setiap halaman.
    total_pages = len(canvas.pages)
    for number, page in enumerate(canvas.pages, start=1):
        canvas.page = page
        canvas.line(MARGIN, PAGE_HEIGHT - FOOTER_Y - 12, MARGIN + CONTENT_WIDTH, PAGE_HEIGHT - FOOTER_Y - 12)
        canvas.text(MARGIN, PAGE_HEIGHT - FOOTER_Y, "Laporan CatatKas", size=7.5, color=_COLOR_MUTED)
        canvas.text(
            MARGIN + CONTENT_WIDTH,
            PAGE_HEIGHT - FOOTER_Y,
            f"Halaman {number} dari {total_pages}",
            size=7.5,
            color=_COLOR_MUTED,
            align="right",
        )
    return canvas.render()
