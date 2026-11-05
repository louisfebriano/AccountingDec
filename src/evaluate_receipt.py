
from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any, Mapping, Sequence

from pydantic import ValidationError

from . import config
from .receipt_inference import (
    ReceiptOutputValidationError,
    extract_receipt_with_llama,
    parse_receipt_model_output,
)
from .receipt_schema import RECEIPT_SIX_FIELD_ITEM_FIELDS, ReceiptSixFieldSchema
from .train_receipt import load_receipt_jsonl, model_ocr_text


RECEIPT_SIX_FIELDS = RECEIPT_SIX_FIELD_ITEM_FIELDS
MATCHED_ITEM_FIELDS = tuple(field for field in RECEIPT_SIX_FIELDS if field != "item_name")


def _normalized_name(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").casefold()).strip()


def _safe_ratio(numerator: int | float, denominator: int | float) -> float:
    return numerator / denominator if denominator else 0.0


def _validated_prediction(row: Mapping[str, Any]) -> dict[str, Any] | None:
    try:
        if isinstance(row.get("raw_output"), str):
            return parse_receipt_model_output(row["raw_output"])
        return ReceiptSixFieldSchema.model_validate(row.get("output"), strict=True).model_dump()
    except (ReceiptOutputValidationError, ValidationError, TypeError, ValueError):
        return None


def _match_items(
    target_items: Sequence[Mapping[str, Any]],
    predicted_items: Sequence[Mapping[str, Any]],
) -> tuple[list[tuple[Mapping[str, Any], Mapping[str, Any]]], int, int]:
    targets_by_name: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for item in target_items:
        targets_by_name[_normalized_name(item.get("item_name"))].append(item)
    pairs: list[tuple[Mapping[str, Any], Mapping[str, Any]]] = []
    false_positive = 0
    for predicted in predicted_items:
        candidates = targets_by_name.get(_normalized_name(predicted.get("item_name"))) or []
        if candidates:
            pairs.append((candidates.pop(0), predicted))
        else:
            false_positive += 1
    false_negative = sum(len(values) for values in targets_by_name.values())
    return pairs, false_positive, false_negative


def _sum_prices(items: Sequence[Mapping[str, Any]]) -> int:
    return sum(item.get("total_price") or 0 for item in items)


def evaluate_receipt_predictions(
    targets: Sequence[Mapping[str, Any]],
    predictions: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Nilai enam field per item; nama barang dicocokkan setelah dinormalisasi."""
    if len(targets) != len(predictions):
        raise ValueError("Jumlah target dan prediksi receipt harus sama.")
    valid_json = exact_matches = total_matches = item_count_matches = 0
    field_correct = {field: 0 for field in MATCHED_ITEM_FIELDS}
    matched_items = item_fp = item_fn = 0

    for target_row, prediction_row in zip(targets, predictions):
        target = ReceiptSixFieldSchema.model_validate(
            target_row["output"],
            strict=True,
        ).model_dump()
        prediction = _validated_prediction(prediction_row)
        if prediction is None:
            item_fn += len(target["items"])
            continue
        valid_json += 1
        exact_matches += prediction == target
        total_matches += _sum_prices(prediction["items"]) == _sum_prices(target["items"])
        item_count_matches += len(prediction["items"]) == len(target["items"])
        pairs, false_positive, false_negative = _match_items(
            target["items"],
            prediction["items"],
        )
        matched_items += len(pairs)
        item_fp += false_positive
        item_fn += false_negative
        for target_item, predicted_item in pairs:
            for field in MATCHED_ITEM_FIELDS:
                field_correct[field] += target_item[field] == predicted_item[field]

    total = len(targets)
    precision = _safe_ratio(matched_items, matched_items + item_fp)
    recall = _safe_ratio(matched_items, matched_items + item_fn)
    return {
        "examples": total,
        "json_validity_rate": _safe_ratio(valid_json, total),
        "item_name_precision": precision,
        "item_name_recall": recall,
        "item_name_f1": _safe_ratio(2 * precision * recall, precision + recall),
        "matched_items": matched_items,
        "matched_item_field_accuracy": {
            field: _safe_ratio(correct, matched_items)
            for field, correct in field_correct.items()
        },
        "item_count_accuracy": _safe_ratio(item_count_matches, total),
        "sum_of_item_prices_accuracy": _safe_ratio(total_matches, total),
        "exact_receipt_match": _safe_ratio(exact_matches, total),
        "receipt_fields": list(RECEIPT_SIX_FIELDS),
    }


def load_prediction_jsonl(path: str | Path) -> list[dict[str, Any]]:
    source = Path(path)
    if not source.is_file():
        raise FileNotFoundError(f"File prediksi receipt tidak ditemukan: {source}")
    rows = []
    for line_number, line in enumerate(source.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Prediksi baris {line_number} bukan JSON valid.") from exc
        if not isinstance(value, dict):
            raise ValueError(f"Prediksi baris {line_number} harus objek JSON.")
        rows.append(value)
    return rows


def collect_model_predictions(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    predictions = []
    for line_number, row in enumerate(rows, start=1):
        try:
            result = extract_receipt_with_llama(
                model_ocr_text(str(row["input"])),
                date.fromisoformat(str(row["reference_date"])),
            )
        except ReceiptOutputValidationError as exc:
            print(f"[receipt-eval] baris {line_number} gagal validasi: {exc}")
            predictions.append({"raw_output": exc.raw_output or ""})
            continue
        predictions.append({"raw_output": result["raw_output"]})
    return predictions


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluasi Soft Prompt Nota CatatKas")
    parser.add_argument("--data", default=config.RECEIPT_EVAL_DATA_PATH)
    parser.add_argument("--predictions", default=None)
    parser.add_argument("--output", default="receipt-evaluation-report.json")
    args = parser.parse_args()

    targets = load_receipt_jsonl(args.data)
    predictions = (
        load_prediction_jsonl(args.predictions)
        if args.predictions
        else collect_model_predictions(targets)
    )
    report = evaluate_receipt_predictions(targets, predictions)
    Path(args.output).write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
