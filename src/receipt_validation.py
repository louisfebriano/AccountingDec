
from __future__ import annotations

import re
from typing import Any, Mapping


def _append_unique(values: list[str], message: str) -> None:
    if message not in values:
        values.append(message)


def _normalized_tokens(value: str) -> list[str]:
    return [
        token
        for token in re.findall(r"[a-z0-9]+", value.casefold())
        if len(token) > 1
    ]


def _supported_by_ocr(value: str | None, ocr_text: str) -> bool:
    if value is None:
        return True
    value_tokens = _normalized_tokens(value)
    if not value_tokens:
        return False
    ocr_tokens = set(_normalized_tokens(ocr_text))
    matched = sum(token in ocr_tokens for token in value_tokens)
    return matched == len(value_tokens)


def validate_receipt_semantics(
    llama_receipt: Mapping[str, Any],
    rule_result: Mapping[str, Any],
    ocr_text: str,
) -> dict[str, Any]:
    rule_receipt = rule_result.get("receipt") or {}
    warnings = list(rule_receipt.get("warnings") or [])
    items = list(llama_receipt.get("items") or [])

    model_dates = {item.get("date") for item in items if item.get("date") is not None}
    rule_date = rule_result.get("date")
    if len(model_dates) > 1 or (model_dates and rule_date not in model_dates):
        _append_unique(
            warnings,
            "Tanggal hasil model berbeda dari tanggal yang dibaca parser OCR.",
        )

    rule_items = list(rule_receipt.get("items") or [])
    if len(rule_items) != len(items):
        _append_unique(
            warnings,
            "Jumlah item hasil model berbeda dari jumlah item parser OCR.",
        )

    for index, item in enumerate(items, start=1):
        item_name = item.get("item_name")
        if not _supported_by_ocr(item_name, ocr_text):
            _append_unique(
                warnings,
                f"Item {index} ({item_name}) tidak memiliki dukungan penuh pada teks OCR.",
            )
        if item.get("total_price") is None:
            _append_unique(warnings, f"Item {index} tidak memiliki harga barang.")

    return {
        "status": "valid" if not warnings else "needs_confirmation",
        "warnings": warnings,
        "audit": {
            "llama": dict(llama_receipt),
            "rule_based": {
                "receipt": rule_receipt,
                "date": rule_date,
                "total_candidates": list(rule_result.get("total_candidates") or []),
            },
        },
    }


def fallback_validation(
    rule_result: Mapping[str, Any],
    reason: str,
) -> dict[str, Any]:
    rule_receipt = rule_result.get("receipt") or {}
    warnings = list(rule_receipt.get("warnings") or [])
    _append_unique(warnings, reason)
    return {
        "status": "needs_confirmation",
        "warnings": warnings,
        "audit": {
            "llama": None,
            "rule_based": {
                "receipt": rule_receipt,
                "date": rule_result.get("date"),
                "total_candidates": list(rule_result.get("total_candidates") or []),
            },
        },
    }
