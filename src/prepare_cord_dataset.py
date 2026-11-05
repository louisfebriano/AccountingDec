
from __future__ import annotations

import argparse
import json
import re
import tempfile
from datetime import date
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence

from . import config
from .cord_dataset import (
    CORD_DATASET_SPLITS,
    build_cord_training_row,
    load_cord_dataset,
    parse_cord_ground_truth,
)


DEFAULT_OCR_CACHE_DIR = "data/raw/cord-ocr"
DEFAULT_REPORT_PATH = "results/cord-prepare-report.json"
# Split uji diproses lebih dulu agar duplikat lintas split dibuang dari train.
SPLIT_PRIORITY = ("test", "validation", "train")


def _write_jsonl(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    content = "".join(
        json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n" for row in rows
    )
    path.write_text(content, encoding="utf-8")


def _normalized_ocr(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "").strip()).casefold()


def deduplicate_by_ocr_text(
    rows: Iterable[Mapping[str, Any]],
    seen: set[str],
) -> list[Mapping[str, Any]]:
    """Simpan kemunculan pertama agar teks OCR yang sama tidak bocor antar split."""
    kept = []
    for row in rows:
        key = _normalized_ocr(row.get("input"))
        if key in seen:
            continue
        seen.add(key)
        kept.append(row)
    return kept


def _save_cord_image(example: Mapping[str, Any], directory: Path, index: int) -> Path:
    image = example.get("image")
    if image is None:
        raise ValueError("Contoh CORD wajib memiliki gambar nota.")
    target = directory / f"cord-{index:05d}.png"
    image.save(target, format="PNG")
    return target


def _run_ocr(example: Mapping[str, Any], index: int) -> dict[str, Any]:
    from .receipt_service import extract_receipt

    with tempfile.TemporaryDirectory(prefix="catatkas-cord-") as directory:
        image_path = _save_cord_image(example, Path(directory), index)
        parsed = extract_receipt(image_path)
    return {
        "ocr_text": str(parsed.get("ocr_text") or parsed.get("ocr_model_text") or ""),
        "date": parsed.get("date"),
    }


def _ground_truth_column(split_data: Any) -> Sequence[Any]:
    """Baca kolom label tanpa men-decode gambar saat hasil OCR sudah ada di cache."""
    if hasattr(split_data, "select_columns"):
        return split_data.select_columns("ground_truth")["ground_truth"]
    return [example.get("ground_truth") for example in split_data]


def _load_ocr_cache(path: Path | None) -> dict[int, dict[str, Any]]:
    if path is None or not path.is_file():
        return {}
    cache = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            entry = json.loads(line)
            # Kegagalan bisa bersifat sementara, jadi nota tersebut dicoba lagi.
            if not entry.get("failed"):
                cache[entry["index"]] = entry
    return cache


def prepare_cord_split(
    dataset: Any,
    split: str,
    *,
    reference_date: date,
    ocr_cache_path: Path | None = None,
    ocr_runner: Callable[[Mapping[str, Any], int], dict[str, Any]] = _run_ocr,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """OCR satu split dan bangun barisnya; hasil OCR di-cache agar bisa dilanjutkan."""
    if split not in CORD_DATASET_SPLITS:
        raise ValueError(f"Split CORD tidak didukung: {split}")
    cache = _load_ocr_cache(ocr_cache_path)
    if ocr_cache_path is not None:
        ocr_cache_path.parent.mkdir(parents=True, exist_ok=True)
    ground_truths = _ground_truth_column(dataset[split])
    rows: list[dict[str, Any]] = []
    stats = {"source": 0, "ocr_failed": 0, "empty_ocr": 0, "no_items": 0}
    for index, raw_ground_truth in enumerate(ground_truths):
        stats["source"] += 1
        entry = cache.get(index)
        if entry is None:
            try:
                entry = {"index": index, **ocr_runner(dataset[split][index], index)}
            except Exception as exc:
                print(f"[cord] {split} #{index} OCR gagal: {type(exc).__name__}", flush=True)
                entry = {"index": index, "ocr_text": "", "date": None, "failed": True}
            if ocr_cache_path is not None:
                with ocr_cache_path.open("a", encoding="utf-8") as handle:
                    handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
            if (index + 1) % 25 == 0:
                print(f"[cord] {split}: {index + 1}/{len(ground_truths)}", flush=True)
        if entry.get("failed"):
            stats["ocr_failed"] += 1
            continue
        if not entry["ocr_text"].strip():
            stats["empty_ocr"] += 1
            continue
        row = build_cord_training_row(
            receipt_id=f"cord-{split}-{index + 1:05d}",
            ocr_text=entry["ocr_text"],
            reference_date=reference_date,
            ground_truth=parse_cord_ground_truth(raw_ground_truth),
            receipt_date=entry.get("date"),
        )
        if not row["output"]["items"]:
            stats["no_items"] += 1
            continue
        rows.append(row)
    return rows, stats


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Persiapan dataset CORD dari Hugging Face")
    parser.add_argument(
        "--splits",
        nargs="*",
        default=list(CORD_DATASET_SPLITS),
        help="Daftar split CORD: train, validation, test (test menjadi file eval).",
    )
    parser.add_argument(
        "--reference-date",
        type=date.fromisoformat,
        default=date.today(),
        help="Tanggal acuan YYYY-MM-DD yang ditulis ke setiap baris.",
    )
    parser.add_argument("--train-output", default=None)
    parser.add_argument("--validation-output", default=None)
    parser.add_argument("--eval-output", default=None)
    parser.add_argument("--ocr-cache-dir", default=DEFAULT_OCR_CACHE_DIR)
    parser.add_argument("--report", default=DEFAULT_REPORT_PATH)
    return parser


def main() -> None:
    args = build_argument_parser().parse_args()
    dataset = load_cord_dataset()
    outputs = {
        "train": args.train_output or config.RECEIPT_CORD_TRAIN_DATA_PATH,
        "validation": args.validation_output or config.RECEIPT_CORD_VALIDATION_DATA_PATH,
        "test": args.eval_output or config.RECEIPT_CORD_EVAL_DATA_PATH,
    }
    seen: set[str] = set()
    report: dict[str, Any] = {"reference_date": args.reference_date.isoformat(), "splits": {}}
    for split in [name for name in SPLIT_PRIORITY if name in args.splits]:
        rows, stats = prepare_cord_split(
            dataset,
            split,
            reference_date=args.reference_date,
            ocr_cache_path=Path(args.ocr_cache_dir) / f"{split}.jsonl",
        )
        kept = deduplicate_by_ocr_text(rows, seen)
        output_path = Path(outputs[split])
        _write_jsonl(output_path, kept)
        items = [item for row in kept for item in row["output"]["items"]]
        report["splits"][split] = {
            **stats,
            "duplicates": len(rows) - len(kept),
            "rows": len(kept),
            "items": len(items),
            "null_quantity": sum(item["quantity"] is None for item in items),
            "null_total_price": sum(item["total_price"] is None for item in items),
            "with_date": sum(item["date"] is not None for item in items),
            "output": str(output_path),
        }
        print(f"CORD split {split}: {len(kept)} baris -> {output_path}", flush=True)
    report_path = Path(args.report)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
