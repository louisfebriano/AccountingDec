
import re
from typing import Optional

_SUFFIX_PATTERN = re.compile(
    r"(\d{1,3}(?:[.,]\d{3})+|\d+(?:[.,]\d+)?)\s*(ribu|rebu|rb|ratus|juta|jt|k)\b",
    re.IGNORECASE,
)

_FULL_NUMBER_PATTERN = re.compile(r"(?:rp\s*)?(\d{1,3}(?:\.\d{3})+)\b", re.IGNORECASE)

_BARE_NUMBER_PATTERN = re.compile(r"\b(\d{4,})\b")

_SUFFIX_MULTIPLIER = {
    "ribu": 1_000,
    "rebu": 1_000,
    "rb": 1_000,
    "k": 1_000,
    "ratus": 100,
    "juta": 1_000_000,
    "jt": 1_000_000,
}


def _parse_number(raw: str) -> float:
    if "." in raw or "," in raw:
        last_sep_idx = max(raw.rfind("."), raw.rfind(","))
        frac_part = raw[last_sep_idx + 1:]
        if len(frac_part) == 3:
            cleaned = raw.replace(".", "").replace(",", "")
            return float(cleaned)
        cleaned = raw.replace(",", ".")
        return float(cleaned)
    return float(raw)


def extract_price_from_text(text: str) -> Optional[float]:
    matches = list(_SUFFIX_PATTERN.finditer(text))
    if matches:
        raw_num, suffix = matches[-1].groups()
        multiplier = _SUFFIX_MULTIPLIER[suffix.lower()]
        return _parse_number(raw_num) * multiplier

    full_matches = list(_FULL_NUMBER_PATTERN.finditer(text))
    if full_matches:
        raw_num = full_matches[-1].group(1).replace(".", "")
        return float(raw_num)

    bare_matches = _BARE_NUMBER_PATTERN.findall(text)
    if bare_matches:
        return float(max(bare_matches, key=lambda s: int(s)))

    return None


def has_explicit_price_format(text: str) -> bool:
    if _SUFFIX_PATTERN.search(text):
        return True
    if _FULL_NUMBER_PATTERN.search(text):
        return True
    return False