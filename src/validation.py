
import re
from typing import Tuple

from .price_utils import has_explicit_price_format

TRANSACTION_KEYWORDS = [
    "beli", "belanja", "restock", "restok", "ristok", "stock", "stok",
    "jual", "terjual", "laku",
    "bayar", "membayar",
    "dapat", "terima", "masuk",
    "keluar", "pengeluaran", "pemasukan",
    "pemasukkan", "pendapatan", "penghasilan", "omzet", "income", "duit",
    "ambil", "order", "pesan", "kulakan", "transfer",
]

_HAS_DIGIT = re.compile(r"\d")


def validate_transaction_context(text: str) -> Tuple[bool, str]:
    if not text or not text.strip():
        return False, "Input kosong"

    if not _HAS_DIGIT.search(text):
        return False, "Tidak ditemukan angka (quantity/harga) pada kalimat"

    text_lower = text.lower()
    has_keyword = any(kw in text_lower for kw in TRANSACTION_KEYWORDS)
    has_price_pattern = has_explicit_price_format(text)

    if not has_keyword and not has_price_pattern:
        return False, "Kalimat tidak mengandung kata kerja transaksi maupun pola harga yang jelas"

    return True, ""
