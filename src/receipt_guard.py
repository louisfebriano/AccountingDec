
"""Penjaga berbasis aturan: tolak foto yang bukan struk sebelum Llama dipanggil.

Mirip classifier `transaction_type.py` pada adapter teks: keputusan dibuat tanpa
model dari sinyal kata kunci dan pola nominal di teks OCR. Jika sinyal struk
tidak cukup, pipeline berhenti dan pengguna diminta mengunggah ulang.
"""
from __future__ import annotations

import re
from typing import Literal

from .receipt_parser import extract_rupiah_values

ReceiptDocumentType = Literal["receipt", "unknown"]

NOT_A_RECEIPT_ERROR = (
    "Foto tidak terlihat seperti struk atau nota belanja. Unggah foto struk yang "
    "jelas dan memuat daftar barang beserta harganya."
)

RECEIPT_PHRASES = (
    "total",
    "subtotal",
    "sub total",
    "grand total",
    "tunai",
    "cash",
    "kembali",
    "kembalian",
    "change",
    "bayar",
    "pembayaran",
    "harga",
    "qty",
    "jumlah",
    "kasir",
    "cashier",
    "struk",
    "nota",
    "invoice",
    "receipt",
    "bill",
    "ppn",
    "pajak",
    "tax",
    "diskon",
    "discount",
    "disc",
    "item",
    "items",
    "npwp",
    "debit",
    "kredit",
    "credit",
    "member",
    "rp",
)

_PHRASE_PATTERN = re.compile(
    r"\b(?:" + "|".join(re.escape(phrase) for phrase in RECEIPT_PHRASES) + r")\b",
    re.IGNORECASE,
)
_AMOUNT_PATTERN = re.compile(r"\d{1,3}(?:[.,]\d{3})+|\d{4,}")
_ITEM_LINE_PATTERN = re.compile(r"[A-Za-z]{2,}.*(?:\d{1,3}(?:[.,]\d{3})+|\d{4,})")

MIN_AMOUNTS = 2
MIN_ITEM_LINES = 2


def receipt_signals(ocr_text: str) -> dict[str, int]:
    text = str(ocr_text or "")
    lines = [line for line in text.splitlines() if line.strip()]
    return {
        "keywords": len({match.group(0).lower() for match in _PHRASE_PATTERN.finditer(text)}),
        # Nominal format bebas (25,000 / 25.000 / 116000.00); OCR sering merusak format.
        "amounts": max(len(extract_rupiah_values(text)), len(_AMOUNT_PATTERN.findall(text))),
        "item_lines": sum(bool(_ITEM_LINE_PATTERN.search(line)) for line in lines),
    }


def classify_receipt_document(ocr_text: str) -> ReceiptDocumentType:
    """Struk wajib punya beberapa nominal, ditambah kata kunci struk atau baris barang."""
    if not ocr_text or not ocr_text.strip():
        return "unknown"
    signals = receipt_signals(ocr_text)
    if signals["amounts"] < MIN_AMOUNTS:
        return "unknown"
    if (
        signals["keywords"] >= 2
        or (signals["keywords"] >= 1 and signals["item_lines"] >= 1)
        or signals["item_lines"] >= MIN_ITEM_LINES
    ):
        return "receipt"
    return "unknown"
