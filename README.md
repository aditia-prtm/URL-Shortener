# URL Shortener (Flask + SQLite)

Aplikasi pemendek URL sederhana menggunakan Python Flask dan SQLite, dengan halaman admin yang dilindungi password dan proteksi CSRF.

## Cara Menjalankan Lagi

1. Buka terminal (PowerShell atau Command Prompt) di folder proyek ini.
2. Aktifkan virtual environment:
   ```powershell
   .\.venv\Scripts\Activate.ps1
   ```
   *(Jika memakai Command Prompt, jalankan `.\.venv\Scripts\activate.bat`)*
3. Jalankan aplikasi:
   ```powershell
   python app.py
   ```
4. Buka browser dan kunjungi `http://127.0.0.1:5000`.
5. Password default saat pertama kali dibuat adalah `admin123` (tersimpan di file `.env`).

## Cara Mengganti Password Admin

1. Buka file `.env` di folder proyek ini.
2. Ubah nilai `ADMIN_PASSWORD` menjadi password baru yang Anda inginkan, misalnya:
   ```env
   ADMIN_PASSWORD=password-baru-yang-kuat
   ```
3. Simpan file `.env`, lalu restart aplikasi (hentikan dengan `Ctrl+C` di terminal, lalu jalankan `python app.py` lagi).

## Menjalankan Pengujian (Test)

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```
