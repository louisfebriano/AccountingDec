
from __future__ import annotations

import json
import re
from datetime import date
from typing import Any, Mapping

from .receipt_schema import ReceiptSixFieldSchema


CORD_DATASET_NAME = "naver-clova-ix/cord-v2"
CORD_DATASET_SPLITS = ("train", "validation", "test")


def load_cord_dataset() -> Any:
    from datasets import load_dataset

    return load_dataset(CORD_DATASET_NAME)


def parse_cord_ground_truth(ground_truth: Any) -> dict[str, Any]:
    if isinstance(ground_truth, Mapping):
        return dict(ground_truth)
    if isinstance(ground_truth, str):
        value = json.loads(ground_truth)
        if not isinstance(value, Mapping):
            raise ValueError("ground_truth CORD harus berupa objek JSON.")
        return dict(value)
    raise ValueError("ground_truth CORD harus berupa string JSON atau mapping.")


def _scalar_text(value: Any) -> str:
    """Beberapa anotasi CORD menyimpan nilai sebagai list; gabungkan menjadi teks."""
    if isinstance(value, (list, tuple)):
        return " ".join(str(part).strip() for part in value if part is not None).strip()
    return str(value if value is not None else "").strip()


def _parse_cord_amount(value: Any) -> int | None:
    """Ubah nominal CORD menjadi rupiah; nominal negatif adalah potongan, bukan barang."""
    text = _scalar_text(value)
    if text.startswith(("-", "–", "—")):
        return None
    text = re.sub(r"[^\d.,]", "", text).strip(".,")
    if not text:
        return None
    # Satu atau dua digit setelah pemisah terakhir adalah sen: 25,000.00 -> 25000.
    text = re.sub(r"[.,]\d{1,2}$", "", text)
    digits = re.sub(r"\D", "", text)
    return int(digits) if digits else None


def _parse_cord_quantity(value: Any) -> tuple[int | float | None, str | None]:
    """Ambil quantity dan satuan dari format seperti `2 x`, `x2`, `1.000X`, `2Prs`."""
    original = _scalar_text(value).replace(" ", "")
    match = re.fullmatch(
        r"[xX*@]?(\d+(?:[.,]\d+)?)(?:[xX]|([A-Za-z]+))?\.?",
        original,
    )
    if not match:
        return None, None
    quantity = float(match.group(1).replace(",", "."))
    if quantity <= 0:
        return None, None
    return (int(quantity) if quantity.is_integer() else quantity), match.group(2)


def _as_entries(value: Any) -> list[Mapping[str, Any]]:
    if isinstance(value, Mapping):
        return [value]
    if isinstance(value, list):
        return [entry for entry in value if isinstance(entry, Mapping)]
    return []


def _cord_item(
    entry: Mapping[str, Any],
    *,
    receipt_date: str | None,
) -> dict[str, Any] | None:
    item_name = _scalar_text(entry.get("nm"))[:200].strip()
    if not item_name:
        return None
    quantity, unit = _parse_cord_quantity(entry.get("cnt"))
    unit_price = _parse_cord_amount(entry.get("unitprice"))
    # Hanya harga barang yang dipakai; pajak, diskon, dan subtotal nota diabaikan.
    total_price = _parse_cord_amount(entry.get("price"))
    if total_price is None:
        total_price = _parse_cord_amount(entry.get("itemsubtotal"))
    if total_price is None and unit_price is not None and quantity is not None:
        total_price = int(round(quantity * unit_price))
    if quantity is None and unit_price and total_price and total_price % unit_price == 0:
        quantity = total_price // unit_price
    return {
        "item_name": item_name,
        "quantity": quantity,
        "unit": unit,
        "total_price": total_price,
        "date": receipt_date,
        "transaction_type": "expense",
    }


def extract_cord_items(
    ground_truth: Mapping[str, Any],
    *,
    receipt_date: str | None = None,
) -> list[dict[str, Any]]:
    """Ubah menu CORD menjadi item enam field tanpa mengarang nilai yang tidak ada."""
    gt_parse = ground_truth.get("gt_parse")
    if not isinstance(gt_parse, Mapping):
        return []
    items: list[dict[str, Any]] = []
    for entry in _as_entries(gt_parse.get("menu")):
        item = _cord_item(entry, receipt_date=receipt_date)
        if item is not None:
            items.append(item)
        # Sub-menu berharga adalah tambahan berbayar; tanpa harga hanya keterangan.
        for sub_entry in _as_entries(entry.get("sub")):
            if _parse_cord_amount(sub_entry.get("price")) is None:
                continue
            sub_item = _cord_item(sub_entry, receipt_date=receipt_date)
            if sub_item is not None:
                items.append(sub_item)
    return items


def build_cord_training_row(
    *,
    receipt_id: str,
    ocr_text: str,
    reference_date: date,
    ground_truth: Mapping[str, Any],
    receipt_date: str | None = None,
    data_origin: str = "real",
) -> dict[str, Any]:
    """Susun satu baris JSONL; `receipt_date` hanya boleh berasal dari teks OCR."""
    normalized_ocr = ocr_text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not normalized_ocr:
        raise ValueError("input OCR harus berupa string non-kosong.")
    items = extract_cord_items(ground_truth, receipt_date=receipt_date)
    output = ReceiptSixFieldSchema.model_validate(
        {"items": items},
        strict=True,
    ).model_dump()
    return {
        "receipt_id": receipt_id,
        "data_origin": data_origin,
        "input": normalized_ocr,
        "reference_date": reference_date.isoformat(),
        "output": output,
    }
