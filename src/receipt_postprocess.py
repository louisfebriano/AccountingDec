
"""Post-processing sistem untuk output soft prompt nota.

Hanya memakai output model, teks OCR, dan tanggal hasil parser aturan;
label tidak pernah dipakai, sehingga aturan ini juga berlaku di produksi.
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Any, Mapping, Sequence

_SUMMARY_NAME_PATTERN = re.compile(
    r"^\W*(?:sub\s*-?\s*total|total|grand\s*total|tax|pajak|ppn|pb1|service|"
    r"svc|disc(?:ount)?|diskon|potongan|tunai|cash|kembali(?:an)?|change|bayar|"
    r"payment|debit|credit|kredit|card|edc|rounding|pembulatan|voucher\s*payment)\b",
    re.IGNORECASE,
)
_HEADER_HINT_PATTERN = re.compile(
    r"\b(?:npwp|telp|tel|phone|fax|jl|jalan|kasir|cashier|no\.?\s*struk|"
    r"invoice|receipt|table|meja)\b|\d{1,2}[./-]\d{1,2}[./-]\d{2,4}|\d{1,2}:\d{2}",
    re.IGNORECASE,
)
_NUMBER_TOKEN = re.compile(r"^[@xX]?\d{1,3}(?:[.,]\d{3})+$|^[@xX]?\d+$")
_MIN_LINE_SIMILARITY = 0.6
_AMOUNT_PATTERN = re.compile(r"\d{1,3}(?:[.,]\d{3})+|\d{4,}")


def _normalized(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").casefold()).strip()


def _number_value(token: str) -> int | None:
    digits = re.sub(r"[^\d]", "", token)
    return int(digits) if digits else None


def fix_letter_zero(name: str) -> str:
    """Ganti angka 0 yang diapit huruf (salah baca OCR untuk huruf O)."""
    fixed = re.sub(
        r"(?<=[A-Za-z])0+(?=[A-Za-z]|\b)",
        lambda match: "O" * len(match.group(0)),
        name,
    )
    return re.sub(r"\b0(?=[A-Za-z]{2})", "O", fixed)


def split_item_line(line: str) -> dict[str, Any]:
    """Pisahkan nama barang dari angka quantity/harga di ujung baris OCR."""
    tokens = line.split()
    numbers: list[int] = []
    while tokens and _NUMBER_TOKEN.match(tokens[-1]) and len(numbers) < 3:
        value = _number_value(tokens[-1])
        if value is None:
            break
        numbers.insert(0, value)
        tokens.pop()
    quantity = line_total = None
    used = 0
    if numbers:
        line_total = numbers[-1]
        used = 1
    if len(numbers) >= 3 and numbers[-3] * numbers[-2] == numbers[-1] and numbers[-3] <= 999:
        quantity = numbers[-3]
        used = 3
    elif len(numbers) >= 2:
        merged = str(numbers[-2])
        total_text = str(numbers[-1])
        prefix = merged[: -len(total_text)] if merged.endswith(total_text) else ""
        if prefix.isdigit() and 0 < int(prefix) <= 99:
            # OCR menggabungkan "1 21500" menjadi "121500".
            quantity = int(prefix)
            used = 2
    # Angka yang bukan qty/harga (mis. ukuran "400") dikembalikan ke nama.
    tokens.extend(str(value) for value in numbers[: len(numbers) - used])
    leading = re.match(r"^(\d{1,2})\s*[xX]?\s+(?=\S*[A-Za-z])", " ".join(tokens))
    name = " ".join(tokens)
    if leading:
        quantity = quantity or int(leading.group(1))
        name = name[leading.end():]
    return {"name": name.strip(), "quantity": quantity, "line_total": line_total}


_SIZE_SUFFIX_PATTERN = re.compile(r"^\d{2,3}(?:[A-Za-z]{1,2}|'S)?$")


def restore_truncated_size(predicted: str, ocr_name: str) -> str:
    """Kembalikan kode ukuran (mis. "400", "72G") yang dipotong model dari nama OCR."""
    ocr_name = fix_letter_zero(ocr_name)
    predicted_key = _normalized(fix_letter_zero(predicted)).replace(" ", "")
    ocr_key = _normalized(ocr_name).replace(" ", "")
    if not predicted_key or not ocr_key.startswith(predicted_key):
        return predicted
    suffix = ocr_key[len(predicted_key):]
    if suffix and _SIZE_SUFFIX_PATTERN.match(suffix):
        return ocr_name
    return predicted


def _best_line(name: str, lines: Sequence[str]) -> tuple[int, float]:
    target = _normalized(name).replace(" ", "")
    best_index, best_score = -1, 0.0
    if not target:
        return best_index, best_score
    for index, line in enumerate(lines):
        candidate = _normalized(split_item_line(line)["name"]).replace(" ", "")
        if not candidate:
            continue
        score = SequenceMatcher(None, target, candidate).ratio()
        if target in candidate or candidate in target:
            score = max(score, min(len(target), len(candidate)) / max(len(target), len(candidate)))
        if score > best_score:
            best_index, best_score = index, score
    return best_index, best_score


def _is_header_text(name: str, header_lines: Sequence[str]) -> bool:
    """Nama barang yang hanya muncul di area header (sebelum barang pertama)."""
    key = _normalized(name).replace(" ", "")
    return len(key) >= 4 and any(
        key in _normalized(line).replace(" ", "") for line in header_lines
    )


def _first_item_line(lines: Sequence[str]) -> int:
    for index, line in enumerate(lines):
        parts = split_item_line(line)
        if parts["line_total"] and re.search(r"[A-Za-z]{2,}", parts["name"]) and not (
            _HEADER_HINT_PATTERN.search(line) or _SUMMARY_NAME_PATTERN.search(parts["name"])
        ):
            return index
    return 0


def postprocess_receipt_prediction(
    prediction: Mapping[str, Any],
    ocr_text: str,
    ocr_date: str | None = None,
) -> dict[str, Any]:
    lines = [line.strip() for line in str(ocr_text or "").splitlines() if line.strip()]
    first_item = _first_item_line(lines)
    # Area header hanya dipercaya bila baris barang pertama berpola "qty harga total";
    # pada nota lain nama barang bisa berada di baris sebelum harganya.
    structured = bool(lines) and split_item_line(lines[first_item])["quantity"] is not None
    # Baris tepat di atas barang pertama bisa berisi nama barang itu sendiri.
    header_lines = [
        line
        for line in lines[: max(first_item - 1, 0)]
        if structured or _HEADER_HINT_PATTERN.search(line)
    ]
    # Baris barang berpola "qty harga total" yang konsisten (hanya pada nota terstruktur).
    item_lines = {
        index: parts
        for index, parts in (
            (index, split_item_line(line)) for index, line in enumerate(lines)
        )
        if structured
        and index >= first_item
        and parts["quantity"] is not None
        and parts["line_total"]
        and re.search(r"[A-Za-z]{2,}", parts["name"])
        and not _SUMMARY_NAME_PATTERN.search(parts["name"])
    }
    used_lines: set[int] = set()
    items: list[dict[str, Any]] = []
    sources: list[tuple[int | None, bool]] = []  # (indeks baris OCR, baris punya harga sendiri)
    for original in prediction.get("items") or []:
        item = dict(original)
        name = str(item.get("item_name") or "")
        if _SUMMARY_NAME_PATTERN.search(name):
            continue
        index, score = _best_line(name, lines)
        is_header = _is_header_text(name, header_lines) or (
            index >= 0
            and score >= _MIN_LINE_SIMILARITY
            and lines[index] in header_lines
            and index < first_item
        )
        if is_header:
            # Model memasangkan teks header dengan harga barang; cari baris barang
            # yang harganya cocok. Jika tidak ada, item dibuang.
            index = _line_for_price(item.get("total_price"), item_lines, used_lines)
            if index is None:
                continue
            name = item_lines[index]["name"]
            score = 1.0
        source: tuple[int | None, bool] = (None, True)
        if index >= 0 and score >= _MIN_LINE_SIMILARITY:
            used_lines.add(index)
            source = (index, _line_has_own_price(lines, index))
            line = lines[index]
            parts = split_item_line(line)
            name = restore_truncated_size(name, parts["name"])
            if parts["quantity"]:
                # Baris berpola "qty harga total" yang konsisten lebih dipercaya.
                item["quantity"] = parts["quantity"]
                if parts["line_total"]:
                    item["total_price"] = parts["line_total"]
        name = fix_letter_zero(name).strip()
        if not name:
            continue
        item["item_name"] = name
        if item.get("date") is None and ocr_date:
            item["date"] = ocr_date
        items.append(item)
        sources.append(source)
    return {"items": _drop_copied_prices(items, sources)}


def _line_for_price(
    price: Any,
    item_lines: Mapping[int, Mapping[str, Any]],
    used_lines: set[int],
) -> int | None:
    """Baris barang belum terpakai yang totalnya sama/hampir sama (selisih ≤5%) dengan harga."""
    if not isinstance(price, int) or price <= 0:
        return None
    candidates = [
        (abs(parts["line_total"] - price), index)
        for index, parts in item_lines.items()
        if index not in used_lines and abs(parts["line_total"] - price) <= price * 0.05
    ]
    return min(candidates)[1] if candidates else None


def _line_has_own_price(lines: Sequence[str], index: int) -> bool:
    """Baris barang punya nominal sendiri, atau nominalnya di baris angka tepat di bawah."""
    if _AMOUNT_PATTERN.search(lines[index]):
        return True
    following = lines[index + 1] if index + 1 < len(lines) else ""
    return bool(re.search(r"\d", following)) and not re.search(r"[A-Za-z]{3,}", following)


def _drop_copied_prices(
    items: list[dict[str, Any]],
    sources: Sequence[tuple[int | None, bool]],
) -> list[dict[str, Any]]:
    """Buang barang yang harganya hanya disalin model dari barang lain.

    Contoh: baris OCR "BREAD N CHEESE DEL" tanpa nominal, tetapi model memberi harga
    yang sama persis dengan barang lain yang nominalnya memang tercetak.
    """
    priced = {
        item.get("total_price")
        for item, (_, has_price) in zip(items, sources)
        if has_price and item.get("total_price")
    }
    return [
        item
        for item, (index, has_price) in zip(items, sources)
        if index is None or has_price or not item.get("total_price")
        or item.get("total_price") not in priced
    ]
