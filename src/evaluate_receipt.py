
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
from .receipt_parser import parse_receipt
from .receipt_postprocess import postprocess_receipt_prediction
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


def _percentage(numerator: int, denominator: int) -> float:
    return numerator / denominator * 100 if denominator else 0.0


def _text_style_field_counts(
    target_item: Mapping[str, Any] | None,
    predicted_item: Mapping[str, Any] | None,
) -> tuple[int, int, int, dict[str, bool]]:
    """Hitung TP/FP/FN per field dengan aturan yang sama seperti evaluate.py."""
    tp = fp = fn = 0
    matches = {}
    for field in RECEIPT_SIX_FIELDS:
        target_value = None if target_item is None else target_item.get(field)
        predicted_value = None if predicted_item is None else predicted_item.get(field)
        if field == "item_name" and target_item is not None and predicted_item is not None:
            matched = True  # pasangan dibentuk dari nama yang cocok setelah normalisasi
        else:
            matched = target_item is not None and predicted_item is not None and (
                target_value == predicted_value
            )
        matches[field] = matched
        if matched:
            tp += target_value is not None
            continue
        fp += predicted_value is not None
        fn += target_value is not None
    return tp, fp, fn, matches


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
    # Metrik versi adapter teks: satu item nota diperlakukan seperti satu transaksi.
    text_tp = text_fp = text_fn = target_item_total = 0
    text_field_correct = {field: 0 for field in RECEIPT_SIX_FIELDS}

    def add_text_counts(target_item, predicted_item):
        nonlocal text_tp, text_fp, text_fn
        tp, fp, fn, matches = _text_style_field_counts(target_item, predicted_item)
        text_tp += tp
        text_fp += fp
        text_fn += fn
        if target_item is not None:
            for field, matched in matches.items():
                text_field_correct[field] += matched

    for target_row, prediction_row in zip(targets, predictions):
        target = ReceiptSixFieldSchema.model_validate(
            target_row["output"],
            strict=True,
        ).model_dump()
        prediction = _validated_prediction(prediction_row)
        target_item_total += len(target["items"])
        if prediction is None:
            item_fn += len(target["items"])
            for target_item in target["items"]:
                add_text_counts(target_item, None)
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
            add_text_counts(target_item, predicted_item)
        paired_targets = {id(target_item) for target_item, _ in pairs}
        paired_predictions = {id(predicted_item) for _, predicted_item in pairs}
        for target_item in target["items"]:
            if id(target_item) not in paired_targets:
                add_text_counts(target_item, None)
        for predicted_item in prediction["items"]:
            if id(predicted_item) not in paired_predictions:
                add_text_counts(None, predicted_item)

    total = len(targets)
    text_precision = _percentage(text_tp, text_tp + text_fp)
    text_recall = _percentage(text_tp, text_tp + text_fn)
    text_correct = sum(text_field_correct.values())
    text_total_fields = target_item_total * len(RECEIPT_SIX_FIELDS)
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
        # Format dan skala (persen) sama dengan laporan evaluate.py adapter teks.
        "text_adapter_metrics": {
            "json_validity_rate": _percentage(valid_json, total),
            "precision": text_precision,
            "recall": text_recall,
            "f1_score": (
                2 * text_precision * text_recall / (text_precision + text_recall)
                if text_precision + text_recall
                else 0.0
            ),
            "overall_field_accuracy": _percentage(text_correct, text_total_fields),
            "field_accuracy": {
                field: _percentage(text_field_correct[field], target_item_total)
                for field in RECEIPT_SIX_FIELDS
            },
            "counts": {
                "total_examples": total,
                "target_items": target_item_total,
                "valid_json": valid_json,
                "invalid_json": total - valid_json,
                "tp": text_tp,
                "fp": text_fp,
                "fn": text_fn,
                "correct_fields": text_correct,
                "total_fields": text_total_fields,
            },
        },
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


def postprocess_predictions(
    rows: Sequence[Mapping[str, Any]],
    predictions: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Terapkan post-processing sistem yang sama dengan API; output invalid tetap invalid."""
    processed = []
    for row, prediction_row in zip(rows, predictions):
        prediction = _validated_prediction(prediction_row)
        if prediction is None:
            processed.append(dict(prediction_row))
            continue
        ocr_text = str(row["input"])
        ocr_date = parse_receipt(
            [{"text": line, "confidence": 1.0} for line in ocr_text.splitlines() if line.strip()]
        ).get("date")
        processed.append(
            {"output": postprocess_receipt_prediction(prediction, model_ocr_text(ocr_text), ocr_date)}
        )
    return processed


SUMMARY_ROWS = (
    ("JSON valid", lambda r: r["json_validity_rate"]),
    ("F1 (versi teks)", lambda r: r["text_adapter_metrics"]["f1_score"] / 100),
    ("Jumlah barang tepat", lambda r: r["item_count_accuracy"]),
    ("Total harga nota tepat", lambda r: r["sum_of_item_prices_accuracy"]),
    (
        "Harga benar pada barang yang cocok",
        lambda r: r["matched_item_field_accuracy"]["total_price"],
    ),
)


def format_summary(report: Mapping[str, Any], title: str = "Evaluasi nota") -> str:
    """Tabel ringkas: kolom tanpa post-processing dan (bila ada) dengan post-processing."""
    columns = [("Tanpa PP", report)]
    if report.get("with_postprocessing"):
        columns.append(("Dengan PP", report["with_postprocessing"]))
    label_width = max(len(title), *(len(label) for label, _ in SUMMARY_ROWS))
    header = f"{title:<{label_width}} | " + " | ".join(f"{name:>9}" for name, _ in columns)
    lines = [header, "-" * len(header)]
    for label, getter in SUMMARY_ROWS:
        values = " | ".join(f"{getter(data) * 100:>8.1f}%" for _, data in columns)
        lines.append(f"{label:<{label_width}} | {values}")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluasi Soft Prompt Nota CatatKas")
    parser.add_argument("--data", default=config.RECEIPT_EVAL_DATA_PATH)
    parser.add_argument("--predictions", default=None)
    parser.add_argument("--output", default="receipt-evaluation-report.json")
    parser.add_argument(
        "--no-postprocess",
        action="store_true",
        help="Laporkan hanya skor mentah tanpa post-processing sistem.",
    )
    args = parser.parse_args()

    targets = load_receipt_jsonl(args.data)
    predictions = (
        load_prediction_jsonl(args.predictions)
        if args.predictions
        else collect_model_predictions(targets)
    )
    report = evaluate_receipt_predictions(targets, predictions)
    if not args.no_postprocess:
        report["with_postprocessing"] = evaluate_receipt_predictions(
            targets,
            postprocess_predictions(targets, predictions),
        )
    Path(args.output).write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    if not args.predictions:
        predictions_path = Path(args.output).with_suffix(".predictions.jsonl")
        predictions_path.write_text(
            "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in predictions),
            encoding="utf-8",
        )
    print(format_summary(report, title=f"{Path(args.data).name} ({len(targets)} nota)"))
    print(f"Laporan lengkap: {args.output}")


if __name__ == "__main__":
    main()
