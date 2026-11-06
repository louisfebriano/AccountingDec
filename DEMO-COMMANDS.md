# Command untuk demo sidang

Jalankan dari folder proyek di PowerShell. Pakai Python global, bukan `.venv`.
Kalau prompt menampilkan `(.venv)`, jalankan `deactivate` dulu.

## 1. Menjalankan aplikasi (website + API)

```powershell
python -m uvicorn src.api:app --port 8000
```

Buka http://localhost:8000. Hentikan dengan `Ctrl+C`.
Saat aplikasi berjalan, GPU dipakai Llama, jadi jangan jalankan training atau evaluasi model bersamaan.

## 2. Menjalankan seluruh tes otomatis (±20 detik, tanpa GPU)

```powershell
python -m unittest discover -s tests
```

Output yang diharapkan: `Ran 264 tests ... OK`.

## 3. Evaluasi nota dari prediksi tersimpan (cepat, tanpa GPU)

Aman dijalankan saat aplikasi berjalan. Hasilnya tabel "Tanpa PP / Dengan PP".

```powershell
python -m src.evaluate_receipt --data data/processed/cord-validation.jsonl --predictions results/eval-six/base-validation.predictions.jsonl --output results/demo-validation.json
```

```powershell
python -m src.evaluate_receipt --data data/processed/cord-eval.jsonl --predictions results/eval-six/cord-base.predictions.jsonl --output results/demo-cord-eval.json
```

```powershell
python -m src.evaluate_receipt --data data/processed/receipt-real-eval.jsonl --predictions results/eval-six/real-base.predictions.jsonl --output results/demo-real.json
```

## 4. Evaluasi nota langsung dengan model (butuh GPU, matikan aplikasi dulu)

Nota asli, 4 nota, sekitar 2–3 menit:

```powershell
python -m src.evaluate_receipt --data data/processed/receipt-real-eval.jsonl --output results/demo-real-live.json
```

`cord-eval` (100 nota) butuh sekitar 25 menit, jadi jangan dijalankan saat sidang. Pakai versi tersimpan di bagian 3.

## 5. Evaluasi adapter teks (transaksi kasual)

Butuh GPU, jadi matikan aplikasi dulu. Durasinya bergantung jumlah data uji.

```powershell
python -m src.evaluate
```

Hasil sebelumnya ada di `results/evaluation_report.json`.

## 6. Pipeline data dan training (cukup ditunjukkan, jangan dijalankan saat sidang)

| Command | Fungsi | Durasi |
|---|---|---|
| `python -m src.prepare_cord_dataset --reference-date 2026-08-26` | Unduh CORD, OCR, bagi train/validation/eval, format 6 field | Berjam-jam (OCR CPU), memakai cache |
| `python -m src.train_receipt --smoke-test` | Uji satu langkah training nota tanpa menyimpan adapter | ±1–2 menit |
| `python -m src.train_receipt` | Training soft prompt nota | ±2 jam |
| `python -m src.train` | Training soft prompt transaksi teks | Lama |

## Angka utama untuk disebut

Adapter nota 6 field (CORD), dengan post-processing:

| | Validation (99) | cord-eval (100) | Nota asli (4) |
|---|---|---|---|
| JSON valid | 99% | 99% | 75% |
| Jumlah barang tepat | 72,7% | 68% | 50% |
| Total harga nota tepat | 69,7% | 61% | 50% |
| Harga benar pada barang yang cocok | 91,2% | 90,6% | 100% |

Batas OCR: hanya 78 dari 99 nota (validation) dan 73 dari 100 (cord-eval) yang semua harganya terbaca PaddleOCR.

## Kalau ada masalah saat demo

- **Website terus "Memeriksa sesi login…"**: aplikasi dijalankan dari `.venv`. Jalankan `deactivate`, lalu ulangi command bagian 1.
- **Nota diproses aturan, bukan model**: cek `extraction_method` di respons. Nilainya harus `llama_soft_prompt_receipt`, bukan `rule_based_fallback`.
- **Mematikan post-processing untuk perbandingan**: set `RECEIPT_POSTPROCESSING_ENABLED=false` di `.env`, lalu restart aplikasi.
