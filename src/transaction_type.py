
import re
from typing import Iterable, Literal, Pattern

TransactionType = Literal["income", "expense", "unknown"]

INCOME_PHRASES = (
    "jual",
    "menjual",
    "terjual",
    "laku",
    "penjualan",
    "pemasukan",
    "pendapatan",
    "hasil penjualan",
    "uang masuk",
    "duit masuk",
    "masuk uang",
    "masuk duit",
    "pemasukkan",
    "penghasilan",
    "omzet",
    "income",
)

EXPENSE_PHRASES = (
    "belanja",
    "restok",
    "restock",
    "ristok",
    "kulakan",
    "pengeluaran",
    "biaya operasional",
    "uang keluar",
    "bayar listrik",
    "bayar sewa",
    "bayar gaji",
    "bayar bahan",
)

_STOCK_RESTOCK_PATTERN = re.compile(
    r"\b(?:stok|stock)\s+"
    r"(?!habis|kosong|menipis|abisin|masih|tinggal|banyak|sedikit|sudah|dah)\b"
    r"[a-z]\w*",
    re.IGNORECASE,
)

_NOMINAL_PATTERN = (
    r"(?:rp\s*)?(?:"
    r"\d{1,3}(?:\s\d{3})+"
    r"|\d{4,}"
    r"|\d+(?:[.,]\d+)?\s*(?:rb|ribu|rebu|k|jt|juta|ratus)"
    r")\b"
)

_INFLOW_VERB_PATTERN = re.compile(
    rf"\b(?:masuk|dapet|dapat|nerima|menerima|terima)\s+{_NOMINAL_PATTERN}"
)

_ORDER_INCOME_PATTERN = re.compile(
    r"\b(?:"
    r"ada\s+(?:yang\s+)?(?:order|mesan|pesan)"
    r"|(?:orderan|pesanan)\s+(?:masuk|datang)"
    r"|(?:terima|menerima|dapat)\s+(?:pesanan|orderan)"
    r")\b"
)

INCOME_CONTEXT_PATTERNS = (
    re.compile(r"\b(?:pelanggan|pembeli)\s+(?:sudah\s+)?(?:bayar|membayar)\b"),
    re.compile(r"\bmenerima\s+pembayaran\s+dari\s+(?:pelanggan|pembeli)\b"),
    _INFLOW_VERB_PATTERN,
    _ORDER_INCOME_PATTERN,
)

_CUSTOMER_PURCHASE_PATTERN = re.compile(
    r"\b(?:pelanggan|pembeli)\s+(?:sudah\s+)?(?:beli|membeli)\b"
)
_PURCHASE_PATTERN = re.compile(r"\b(?:beli|membeli)\b")

_PAYMENT_PURPOSE_PATTERN = re.compile(
    r"\b(?:bayar|membayar|byr)\b.{0,60}?"
    r"\b(?:listrik|air|wifi|internet|sewa|kontrakan|lapak|gaji|bahan|supplier|"
    r"pemasok|tagihan|utang|hutang|cicilan|sampah|kebersihan|transport|bensin|"
    r"parkir|pajak|iuran)\b"
)

_OUTFLOW_VERB_PATTERN = re.compile(rf"\bkeluar\s+{_NOMINAL_PATTERN}")

EXPENSE_CONTEXT_PATTERNS = (
    re.compile(
        r"\b(?:bayar|membayar)\s+(?:tagihan\s+)?"
        r"(?:listrik|sewa|gaji|bahan)\b"
    ),
    re.compile(r"\b(?:bayar|membayar)\s+(?:ke\s+)?(?:supplier|pemasok)\b"),
    re.compile(r"\b(?:saya|aku|kami|kita)\s+(?:beli|membeli)\b"),
    _PAYMENT_PURPOSE_PATTERN,
    _OUTFLOW_VERB_PATTERN,
)

# Transfer uang tidak memiliki barang. Arah ditentukan kata depan tujuan/asal:
# "transfer 200rb ke mas joko" = uang keluar, "terima transfer dari pelanggan" = masuk.
_TRANSFER_VERB = r"(?:transfer|transferan|tf|trf)"
_SEND_MONEY_VERB = r"(?:kirim|ngirim|mengirim|kirimin|ngirimin|mengirimkan)"
_MONEY_WORD = r"(?:uang|duit|dana|saldo)"

_TRANSFER_OUT_PATTERN = re.compile(
    rf"\b(?:{_TRANSFER_VERB}|{_SEND_MONEY_VERB}\s+(?:{_MONEY_WORD}|{_NOMINAL_PATTERN}))"
    rf"\b.{{0,60}}?\bke\b"
)
_TRANSFER_IN_PATTERN = re.compile(
    rf"\b(?:terima|nerima|menerima|dapat|dapet|ada)\s+(?:{_TRANSFER_VERB}|kiriman)\b"
    rf"|\b(?:{_TRANSFER_VERB}|kiriman)\s+(?:{_MONEY_WORD}\s+)?(?:masuk|dari)\b"
)

GENERAL_INCOME_PHRASES = (
    "pemasukan",
    "pemasukkan",
    "duit masuk",
    "uang masuk",
    "masuk uang",
    "masuk duit",
    "pendapatan",
    "penghasilan",
    "omzet",
    "hasil penjualan",
    "income",
)


def _normalize_for_matching(text: str) -> str:
    normalized = re.sub(r"[^\w]+", " ", text.casefold(), flags=re.UNICODE)
    return re.sub(r"\s+", " ", normalized).strip()


def _compile_phrase_pattern(phrases: Iterable[str]) -> Pattern[str]:
    alternatives = []
    for phrase in sorted(phrases, key=len, reverse=True):
        words = [re.escape(word) for word in phrase.split()]
        alternatives.append(r"\s+".join(words))
    return re.compile(rf"\b(?:{'|'.join(alternatives)})\b")


_INCOME_PHRASE_PATTERN = _compile_phrase_pattern(INCOME_PHRASES)
_EXPENSE_PHRASE_PATTERN = _compile_phrase_pattern(EXPENSE_PHRASES)
_GENERAL_INCOME_PATTERN = _compile_phrase_pattern(GENERAL_INCOME_PHRASES)
_ITEM_SALE_SIGNAL_PATTERN = re.compile(
    r"\b(?:jual|menjual|terjual|laku)\b|"
    r"\b(?:pelanggan|pembeli)\s+(?:sudah\s+)?(?:beli|membeli)\b"
)


def _matches_context(text: str, patterns: Iterable[Pattern[str]]) -> bool:
    return any(pattern.search(text) is not None for pattern in patterns)


def _transfer_direction(normalized: str) -> TransactionType:
    incoming = _TRANSFER_IN_PATTERN.search(normalized) is not None
    outgoing = _TRANSFER_OUT_PATTERN.search(normalized) is not None
    if incoming == outgoing:
        return "unknown"
    return "income" if incoming else "expense"


def _phrase_signals(normalized: str) -> tuple[bool, bool]:
    """Sinyal pemasukan/pengeluaran selain transfer (jual, beli, bayar, dst.)."""
    customer_purchase = _CUSTOMER_PURCHASE_PATTERN.search(normalized) is not None
    has_purchase = _PURCHASE_PATTERN.search(normalized) is not None
    has_income = (
        _INCOME_PHRASE_PATTERN.search(normalized) is not None
        or _matches_context(normalized, INCOME_CONTEXT_PATTERNS)
        or customer_purchase
    )
    has_expense = (
        _EXPENSE_PHRASE_PATTERN.search(normalized) is not None
        or _matches_context(normalized, EXPENSE_CONTEXT_PATTERNS)
        or (_STOCK_RESTOCK_PATTERN.search(normalized) is not None)
        or (has_purchase and not customer_purchase)
    )

    return has_income, has_expense


def classify_transaction_type(text: str) -> TransactionType:
    if not text or not text.strip():
        return "unknown"

    normalized = _normalize_for_matching(text)
    has_income, has_expense = _phrase_signals(normalized)
    transfer = _transfer_direction(normalized)
    has_income = has_income or transfer == "income"
    has_expense = has_expense or transfer == "expense"

    if has_income == has_expense:
        return "unknown"
    return "income" if has_income else "expense"


def money_transfer_type(text: str) -> TransactionType:
    """Arah transfer uang murni (tanpa jual/beli/bayar barang), atau ``unknown``.

    Transfer murni tidak menyebut barang, sehingga dapat diekstrak tanpa model:
    item_name, quantity, dan unit selalu ``null``.
    """
    if not text or not text.strip():
        return "unknown"
    normalized = _normalize_for_matching(text)
    has_income, has_expense = _phrase_signals(normalized)
    if has_income or has_expense:
        return "unknown"
    return _transfer_direction(normalized)

#tanpa model
def is_general_income_transaction(text: str) -> bool:
    if classify_transaction_type(text) != "income":
        return False
    normalized = _normalize_for_matching(text)
    return (
        _GENERAL_INCOME_PATTERN.search(normalized) is not None
        and _ITEM_SALE_SIGNAL_PATTERN.search(normalized) is None
    )
