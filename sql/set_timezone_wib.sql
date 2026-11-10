-- Atur zona waktu database CatatKas ke WIB (Asia/Jakarta).
--
-- Semua kolom waktu (created_at, updated_at, audit_logs.created_at, dst.) bertipe
-- timestamptz: PostgreSQL menyimpan titik waktu absolut, sedangkan tampilannya
-- mengikuti setelan "timezone" sesi. Migrasi ini membuat default now(), hasil
-- query, SQL Editor, dan Table Editor Supabase menampilkan jam WIB (+07:00).
--
-- Aman dijalankan berulang kali. Sesi yang sudah terbuka (termasuk pool koneksi
-- server) baru memakai setelan ini setelah tersambung ulang; restart API bila perlu.

do $$
begin
    execute format(
        'alter database %I set timezone to %L',
        current_database(),
        'Asia/Jakarta'
    );
end
$$;

-- Terapkan juga ke sesi yang sedang menjalankan migrasi ini.
set timezone to 'Asia/Jakarta';

-- Verifikasi: kolom offset harus +07.
select now() as waktu_sekarang, current_setting('timezone') as zona_waktu;
