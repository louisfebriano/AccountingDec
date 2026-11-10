# CatatKas

**Pencatat transaksi UMKM yang bisa menerima teks, suara, dan foto nota.**

CatatKas mengubah satu kalimat, satu rekaman suara, atau satu foto nota menjadi
transaksi yang rapi. Hasil ekstraksi selalu ditampilkan lebih dulu untuk
diperiksa dan diedit sebelum disimpan ke database.

Dikembangkan oleh **Louis Febriano** dengan Python, FastAPI, PostgreSQL
Supabase, dan Llama 3.2 3B-Instruct.

## Fitur utama

- **Catat lewat teks** — tulis transaksi seperti biasa, misalnya
  `kemarin beli gas 3kg 2 tabung total 180rb`. Transfer uang juga dikenali:
  `tadi transfer 200rb ke mas joko` menjadi pengeluaran dan
  `terima transfer 150rb dari pelanggan` menjadi pemasukan. Transfer murni
  diproses tanpa Llama; nama barang, quantity, dan unit selalu `null`.
  Niat atau rencana (`saya mau ristok 2 dus kotak makan`, `besok beli gas`,
  `pelanggan belum bayar`) ditolak karena transaksinya belum terjadi, kecuali
  ada penanda selesai seperti "sudah"/"lunas". Lebih dari satu transaksi dalam
  satu input (`jual nasi 200rb terus beli telur 50rb`) juga ditolak; satu
  transaksi dengan beberapa barang (`beli gula 1kg dan telur 1kg 30rb`) tetap
  diterima.
- **Catat lewat suara** — rekam ucapan, lalu transkrip dan angkanya dirapikan
  otomatis.
  Untuk pengujian tanpa rekaman, `POST /extract/voice-transcript`
  (`{"transcript": "...", "reference_date": "YYYY-MM-DD"}`) menjalankan pipeline
  suara yang sama mulai dari transkrip. Koleksi Bruno ada di `bruno/catatkas-e2e`.
- **Scan nota** — foto nota cetak, lalu rincian barang dibaca dengan OCR dan
  ditampilkan untuk dikonfirmasi.
- **Tambah manual** — isi transaksi tanpa memanggil model AI.
- **Kategori UMKM** — kelompokkan transaksi sebagai bahan baku, operasional,
  penjualan, dan lain-lain.
- **Riwayat dan laporan** — cari, edit, hapus, filter periode/kategori, serta
  lihat ringkasan dan grafik tujuh hari.
- **Unduh laporan PDF** — tombol *Unduh laporan PDF* pada kartu filter membuat
  laporan sesuai periode (minggu/bulan/tahun/tanggal khusus/semua) dan kategori
  yang dipilih. PDF dibuat server langsung dari database
  (`GET /transactions/report.pdf?start=YYYY-MM-DD&end=YYYY-MM-DD&category=…`),
  sehingga tidak terbatas pada 50 transaksi cache browser (maksimal 5.000
  transaksi per laporan). Isinya: ringkasan pemasukan/pengeluaran/saldo,
  ringkasan per kategori, dan rincian transaksi. Tidak butuh library tambahan.
- **Panduan input** — setiap fitur (teks, suara, foto nota, filter, form
  manual, konfirmasi) menampilkan panduan singkat dan contoh pengisian di
  bawah kolomnya.
- **PWA** — bisa dipasang di layar utama HP dan tetap bisa membuka riwayat
  terakhir saat offline.
- **Multi-akun** — setiap pengguna hanya dapat melihat datanya sendiri.

## Cara kerja singkat

```text
Teks   ─────────────────────────────┐
Suara  → Whisper → koreksi angka   ─┼→ validasi → konfirmasi → PostgreSQL
Foto   → OCR → Soft Prompt Nota    ─┘
```

Semua input melewati aturan **satu input = satu transaksi**. Satu foto nota
menghasilkan satu transaksi induk; barang-barangnya disimpan sebagai rincian
nota, bukan transaksi terpisah.

## Mulai cepat

### Yang perlu disiapkan

| Kebutuhan | Keterangan |
|---|---|
| Python 3.11 | Versi lain mungkin belum didukung oleh semua dependensi. |
| Akun Hugging Face | Untuk mengunduh Llama 3.2 3B-Instruct yang aksesnya dibatasi (gated). |
| Proyek Supabase | Untuk database PostgreSQL dan login email/password. |
| GPU (opsional) | CPU bisa dipakai, tetapi inferensi akan terasa jauh lebih lambat. |
| Node.js 20+ (opsional) | Hanya diperlukan untuk menjalankan tes frontend. |

### 1. Siapkan proyek

```powershell
git clone <URL_REPOSITORY>
cd skripsi
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Pengguna macOS/Linux dapat mengaktifkan virtual environment dengan
`source .venv/bin/activate`.

### 2. Siapkan file `.env`

```powershell
Copy-Item .env.example .env
```

Buka `.env`, lalu isi minimal nilai berikut:

```dotenv
HF_TOKEN=token_huggingface_anda
DATABASE_URL=postgresql://postgres.PROJECT_REF:PASSWORD@HOST:5432/postgres
SUPABASE_URL=https://PROJECT_REF.supabase.co
SUPABASE_PUBLISHABLE_KEY=sb_publishable_xxx
MODEL_WARMUP_ON_STARTUP=false
```

Jangan pernah commit file `.env`. Untuk pengembangan lokal, biarkan
`AUTH_COOKIE_SECURE=false`; ubah menjadi `true` jika aplikasi diakses lewat
HTTPS.

### 3. Siapkan database

1. Buat proyek baru di [Supabase](https://supabase.com/).
2. Buka **SQL Editor**, lalu jalankan isi
   [`sql/supabase_schema.sql`](sql/supabase_schema.sql), kemudian
   [`sql/set_timezone_wib.sql`](sql/set_timezone_wib.sql) agar database
   memakai jam WIB (Asia/Jakarta). Server juga selalu mengirim `created_at`,
   `updated_at`, dan waktu audit dengan offset `+07:00`, serta memakai tanggal
   Jakarta saat tanggal acuan tidak dikirim (server Render berjalan dalam UTC).
3. Aktifkan login email di **Authentication → Sign In / Providers → Email**.
4. Ambil connection string dan API key dari menu **Connect** di dashboard
   Supabase, lalu masukkan ke `.env`.

Sudah punya database CatatKas versi lama? Jalankan migrasi yang sesuai dari
folder [`sql/`](sql/) — lihat [panduan instalasi](docs/instalasi.md).

### 4. Jalankan aplikasi

```powershell
uvicorn src.api:app --reload --port 8000
```

Buka <http://localhost:8000/>. Daftar akun, login, lalu coba catat transaksi
pertama.

Ingin mencoba aplikasi tanpa mengisi form login? Aktifkan mode demo pada `.env`:

```dotenv
AUTO_LOGIN_ENABLED=true
AUTO_LOGIN_EMAIL=testing@yopmail.com
AUTO_LOGIN_PASSWORD=123123123
```

Selama opsi ini aktif, PWA otomatis masuk memakai akun tersebut. Kredensial
hanya dibaca server dan tidak pernah dikirim ke browser, tetapi semua pengunjung
berbagi satu akun. Matikan (`AUTO_LOGIN_ENABLED=false`) pada produksi.

> Saat pertama kali dipakai, model Llama, Whisper, dan PaddleOCR akan diunduh.
> Proses ini membutuhkan internet dan bisa memakan waktu beberapa menit.
> Request pertama juga akan lebih lambat karena model harus dimuat ke memori.

### 5. Pastikan layanan siap

```powershell
curl http://localhost:8000/health/database
curl http://localhost:8000/health/auth
```

Kedua endpoint harus mengembalikan status siap. Jika muncul `503`, periksa
kembali isi `.env` dan koneksi Supabase.

## Perintah yang sering dipakai

| Perintah | Fungsi |
|---|---|
| `uvicorn src.api:app --reload --port 8000` | Menjalankan API dan PWA. |
| `python -m unittest discover -s tests -v` | Menjalankan seluruh tes backend. |
| `npm run test:frontend` | Menjalankan tes frontend (tanpa install package tambahan). |
| `python -m src.train` | Melatih ulang Soft Prompt transaksi. |
| `python -m src.train_receipt --smoke-test` | Uji satu langkah training nota tanpa menyimpan adapter. |
| `python -m src.train_receipt` | Melatih Soft Prompt nota. |
| `python -m src.prepare_cord_dataset` | Persiapan dataset CORD dari Hugging Face → JSONL nota untuk training/validasi. |
| `python -m src.evaluate_receipt` | Evaluasi enam field per item nota, tanpa WER/CER. |

Hentikan server sebelum training jika GPU hanya 6 GB. Training dan server tidak
bisa berbagi satu salinan base model.

### Dataset CORD untuk fitur foto nota

Selain dataset sintetis lokal, fitur foto nota dapat dilatih dan divalidasi dengan
dataset [CORD v2](https://huggingface.co/datasets/naver-clova-ix/cord-v2) dari
Hugging Face:

```python
from datasets import load_dataset

ds = load_dataset("naver-clova-ix/cord-v2")
```

Persiapan data memerlukan PaddleOCR karena CORD membawa gambar nota dan ground
truth, sedangkan CatatKas memakai teks OCR sebagai input training:

```powershell
python -m src.prepare_cord_dataset --reference-date 2026-08-26
```

Hasil JSONL (train/validation/eval) dapat dipakai ulang untuk training:

```dotenv
RECEIPT_TRAIN_DATA_PATH=data/processed/cord-train.jsonl
RECEIPT_VALIDATION_DATA_PATH=data/processed/cord-validation.jsonl
RECEIPT_EVAL_DATA_PATH=data/processed/cord-eval.jsonl
```

Soft Prompt Nota menghasilkan `{"items": [...]}` dengan enam field per item:
`item_name`, `quantity`, `unit`, `total_price`, `date`, dan `transaction_type`.
Total transaksi dihitung dari harga barang; merchant, nomor nota, subtotal, diskon,
pajak, dan biaya layanan tidak diekstrak model. Split resmi CORD dipakai apa adanya
(`test` menjadi file eval), hasil OCR di-cache di `data/raw/cord-ocr/`, dan `date`
hanya diisi jika terbaca dari OCR. Kontrak ini memakai
`RECEIPT_SOFT_PROMPT_CONTRACT_VERSION=2`, jadi adapter lama harus dilatih ulang.

Alur foto nota di API:

- **Penjaga bukan struk** (`src/receipt_guard.py`, `RECEIPT_DOCUMENT_GUARD_ENABLED=true`):
  seperti classifier teks, teks OCR diperiksa dengan aturan (beberapa nominal + kata
  kunci struk atau baris barang). Foto yang bukan struk ditolak dengan HTTP 422
  sebelum Llama dipanggil.
- **Post-processing** (`src/receipt_postprocess.py`, `RECEIPT_POSTPROCESSING_ENABLED=true`):
  membuang baris total/pajak/header, memperbaiki salah baca 0/O, mengambil qty dan
  harga dari baris OCR yang konsisten, dan mengisi tanggal dari parser.
- **Nama toko** tidak diekstrak; pengguna dapat mengisinya manual (opsional, default
  kosong) di dialog konfirmasi nota.

## Dokumentasi

| Dokumen | Isi |
|---|---|
| [Panduan penggunaan](docs/penggunaan.md) | Cara memakai teks, suara, Scan Nota, kategori, riwayat, dan PWA. |
| [Instalasi dan konfigurasi](docs/instalasi.md) | Setup Supabase, daftar environment variable, akses dari HP, dan troubleshooting. |
| [Deployment](docs/deployment.md) | Render Free + Cloudflare Tunnel, AI tetap di laptop, dan hosting PWA. |
| [Pengembangan dan evaluasi](docs/pengembangan.md) | Arsitektur kode, dataset, training, evaluasi, dan pengujian. |
| [Dokumentasi developer](docs/dev/README.md) | Penjelasan kode per fitur (teks, suara, foto nota) dari input sampai tersimpan, plus kamus kode dan rencana belajar. |
| [API](docs/api.md) | Endpoint, contoh request/response, dan kode error. |
| [Buku panduan](docs/guidebook/catatkas-guidebook.pdf) | Buku panduan A4 bergambar (19 halaman) untuk pengguna dan instalasi. |
| [Buku panduan developer](docs/dev/catatkas-dev-guidebook.pdf) | Buku panduan A4 cetak (24 halaman) untuk membaca isi kode CatatKas sendiri: fitur teks, suara, foto nota, data, model, dan praktik debugging. |

## Struktur proyek

```text
src/       Backend FastAPI, pipeline AI, OCR, database, dan autentikasi
pwa/       Frontend PWA tanpa framework atau proses build
sql/       Schema awal dan migrasi Supabase
docs/      Panduan penggunaan, instalasi, deployment, pengembangan, API, dan docs/dev/ untuk pembaca kode
tests/     Tes backend (unittest) dan frontend (node:test)
data/      Dataset JSONL, anotasi, dan gambar nota
adapters/  Hasil training Soft Prompt (tidak di-commit)
functions/ Proksi API Cloudflare Pages (opsional, deployment)
scripts/   Skrip bantu lokal, termasuk start_ai_service.ps1
```

## Batasan penting

- Satu input hanya boleh berisi **satu transaksi**.
- PWA tidak menjalankan AI secara offline; backend tetap harus dapat diakses.
- Scan Nota saat ini fokus pada **nota cetak** berbahasa Indonesia. Nota tulisan
  tangan, buram, atau terpotong bisa gagal dibaca.
- Ekstraksi item dan nominal bersifat *best-effort*. Selalu periksa dialog
  konfirmasi sebelum menyimpan.
- Adapter Soft Prompt Nota belum disertakan. Tanpa adapter, Scan Nota memakai
  fallback berbasis aturan yang ditandai jelas pada respons.
- Belum tersedia reset password dari UI, MFA, role admin, atau sinkronisasi
  offline.

## Keamanan dan privasi

- Password database, token, dan session tidak pernah dikirim ke JavaScript.
- Setiap query transaksi dibatasi oleh `user_id` dari session server.
- Foto dan audio tidak disimpan permanen; file sementara selalu dihapus.
- Teks OCR tidak menjadi data transaksi. Audit log hanya menyimpan salinan
  terbatas untuk keperluan audit.
- Output mentah model tidak dikirim ke database.
- `localStorage` hanya cache tampilan maksimal 50 transaksi per akun.

## Lisensi

Repositori ini dibuat untuk keperluan skripsi. Belum ada lisensi open source
yang dinyatakan secara eksplisit.
