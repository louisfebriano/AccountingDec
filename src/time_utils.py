"""Sumber waktu aplikasi dalam zona Waktu Indonesia Barat (WIB, Asia/Jakarta).

Server produksi (Render) berjalan dengan jam UTC, sedangkan pengguna CatatKas
berada di WIB. Semua timestamp yang dikirim ke database dan tanggal "hari ini"
di server diambil dari modul ini agar konsisten mengikuti jam Jakarta.

Indonesia tidak memakai daylight saving time, sehingga offset tetap +07:00
dipakai langsung tanpa bergantung pada paket ``tzdata``.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

WIB_TIMEZONE_NAME = "Asia/Jakarta"
WIB = timezone(timedelta(hours=7), "WIB")


def now_wib() -> datetime:
    """Waktu sekarang (timezone-aware) dengan offset +07:00."""
    return datetime.now(WIB)


def today_wib() -> date:
    """Tanggal hari ini menurut jam Jakarta, bukan jam sistem server."""
    return now_wib().date()


def to_wib(value: datetime | None) -> datetime | None:
    """Ubah datetime ke WIB; datetime naif dianggap UTC seperti default PostgreSQL."""
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(WIB)
