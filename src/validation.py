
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

# Niat/rencana: transaksi belum terjadi sehingga tidak boleh dicatat sebagai kas.
_PLANNED_PATTERN = re.compile(
    r"\b(?:mau|akan|ingin|pengen|pengin|pingin|kepengen|hendak|berencana|"
    r"rencana(?:nya)?|nanti|ntar|entar|besok|lusa)\b"
    r"|\b(?:minggu|bulan|tahun)\s+depan\b"
    r"|\bbelum\s+(?:di)?(?:beli|bayar|jual|terjual|laku|transfer|kirim|ambil|lunas)\b",
    re.IGNORECASE,
)
# Penanda bahwa transaksi sudah terjadi, misalnya "pesanan besok sudah dibayar 200rb".
_COMPLETED_PATTERN = re.compile(
    r"\b(?:sudah|udah|udh|sdh|telah|barusan|lunas)\b",
    re.IGNORECASE,
)
_PAST_RELATIVE_PATTERN = re.compile(r"\bkemarin\s+lusa\b", re.IGNORECASE)

# Satu input = satu transaksi. Kalimat dipecah per kata sambung; tiap bagian yang
# punya kata kerja transaksi DAN nominal uang dihitung sebagai satu transaksi.
_CLAUSE_SPLIT_PATTERN = re.compile(
    r"\b(?:terus|trus|lalu|kemudian|habis\s+itu|abis\s+itu|setelah\s+itu|"
    r"sesudah\s+itu|dan|serta|plus)\b|[,;]",
    re.IGNORECASE,
)
_CLAUSE_VERB_PATTERN = re.compile(
    r"\b(?:beli|membeli|belanja|restok|restock|ristok|kulakan|jual|menjual|terjual|"
    r"laku|bayar|membayar|byr|transfer|tf|trf|terima|nerima|menerima|dapat|dapet)\b",
    re.IGNORECASE,
)
_CLAUSE_MONEY_PATTERN = re.compile(
    r"\b(?:ribu|rebu|rb|ratus|juta|jt|k|rp)\b|\d+\s*(?:rb|k|jt)\b|\brp\s*\d"
    r"|\b\d{1,3}(?:\.\d{3})+\b|\b\d{4,}\b",
    re.IGNORECASE,
)

MULTIPLE_TRANSACTIONS_REASON = (
    "Satu input hanya boleh berisi satu transaksi. Ditemukan lebih dari satu "
    "transaksi; catat masing-masing secara terpisah"
)


def count_transaction_clauses(text: str) -> int:
    """Jumlah bagian kalimat yang masing-masing berupa transaksi bernominal."""
    clauses = _CLAUSE_SPLIT_PATTERN.split(text or "")
    return sum(
        1
        for clause in clauses
        if _CLAUSE_VERB_PATTERN.search(clause) and _CLAUSE_MONEY_PATTERN.search(clause)
    )


PLANNED_TRANSACTION_REASON = (
    "Transaksi belum terjadi (masih rencana). Catat setelah transaksi benar-benar terjadi"
)


def is_planned_transaction(text: str) -> bool:
    """True jika kalimat berupa niat/rencana, bukan transaksi yang sudah terjadi."""
    cleaned = _PAST_RELATIVE_PATTERN.sub(" ", text or "")
    if _PLANNED_PATTERN.search(cleaned) is None:
        return False
    return _COMPLETED_PATTERN.search(cleaned) is None


def validate_transaction_context(text: str) -> Tuple[bool, str]:
    if not text or not text.strip():
        return False, "Input kosong"

    if count_transaction_clauses(text) > 1:
        return False, MULTIPLE_TRANSACTIONS_REASON

    if not _HAS_DIGIT.search(text):
        return False, "Tidak ditemukan angka (quantity/harga) pada kalimat"

    text_lower = text.lower()
    has_keyword = any(kw in text_lower for kw in TRANSACTION_KEYWORDS)
    has_price_pattern = has_explicit_price_format(text)

    if not has_keyword and not has_price_pattern:
        return False, "Kalimat tidak mengandung kata kerja transaksi maupun pola harga yang jelas"

    if is_planned_transaction(text):
        return False, PLANNED_TRANSACTION_REASON

    return True, ""
