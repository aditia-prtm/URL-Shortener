import hmac
import os
import re
import secrets
import sqlite3
import string
from datetime import datetime
from functools import wraps
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv
from flask import (
    Flask,
    abort,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_wtf.csrf import CSRFError, CSRFProtect

BASE_DIR = Path(__file__).resolve().parent
CUSTOM_CODE_RE = re.compile(r"^[A-Za-z0-9-]+$")
CODE_ALPHABET = string.ascii_letters + string.digits
CODE_LENGTH = 6
RESERVED_CODES = {"login", "logout", "hapus", "static", "favicon.ico"}

csrf = CSRFProtect()


def get_db(app: Flask) -> sqlite3.Connection:
    """Buka koneksi SQLite per request dan simpan di `g`."""
    if "db" not in g:
        g.db = sqlite3.connect(app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
    return g.db


def init_db(app: Flask) -> None:
    """Buat tabel database SQLite jika belum ada."""
    db_path = Path(app.config["DATABASE"])
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS links (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT NOT NULL UNIQUE,
                original_url TEXT NOT NULL,
                clicks INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.commit()


def is_valid_http_url(url: str) -> bool:
    """Pastikan URL diawali http:// atau https:// dan memiliki host."""
    parsed = urlparse(url)
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def generate_unique_code(db: sqlite3.Connection) -> str:
    """Hasilkan kode acak 6 karakter yang belum dipakai di database."""
    for _ in range(20):
        candidate = "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))
        if candidate.lower() in RESERVED_CODES:
            continue
        existing = db.execute(
            "SELECT 1 FROM links WHERE code = ?", (candidate,)
        ).fetchone()
        if existing is None:
            return candidate
    raise RuntimeError("Gagal menghasilkan kode unik.")


def create_app(test_config: dict | None = None) -> Flask:
    """Application factory untuk aplikasi URL shortener Flask."""
    load_dotenv(BASE_DIR / ".env")

    app = Flask(__name__)
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("SECRET_KEY", ""),
        ADMIN_PASSWORD=os.environ.get("ADMIN_PASSWORD", ""),
        DATABASE=str(BASE_DIR / "links.db"),
    )

    if test_config is not None:
        app.config.update(test_config)

    if not app.config["SECRET_KEY"] or not app.config["ADMIN_PASSWORD"]:
        raise RuntimeError(
            "SECRET_KEY dan ADMIN_PASSWORD harus diatur di file .env."
        )

    csrf.init_app(app)
    init_db(app)

    @app.teardown_appcontext
    def close_db(_error: BaseException | None) -> None:
        db = g.pop("db", None)
        if db is not None:
            db.close()

    def login_required(view):
        @wraps(view)
        def wrapped_view(**kwargs):
            if not session.get("is_admin"):
                flash("Silakan login terlebih dahulu untuk mengakses halaman ini.", "error")
                return redirect(url_for("login"))
            return view(**kwargs)

        return wrapped_view

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if session.get("is_admin"):
            return redirect(url_for("index"))

        if request.method == "POST":
            password = request.form.get("password", "")
            expected = app.config["ADMIN_PASSWORD"]
            if password and hmac.compare_digest(password, expected):
                session.clear()
                session["is_admin"] = True
                flash("Berhasil login sebagai admin.", "success")
                return redirect(url_for("index"))
            flash("Password salah. Silakan coba lagi.", "error")

        return render_template("login.html")

    @app.route("/logout", methods=["POST"])
    def logout():
        session.clear()
        flash("Anda telah keluar.", "info")
        return redirect(url_for("login"))

    @app.route("/", methods=["GET", "POST"])
    @login_required
    def index():
        db = get_db(app)

        if request.method == "POST":
            original_url = request.form.get("original_url", "").strip()
            custom_code = request.form.get("custom_code", "").strip()

            if not is_valid_http_url(original_url):
                flash(
                    "URL tidak valid. Pastikan diawali http:// atau https://.",
                    "error",
                )
                return redirect(url_for("index"))

            if custom_code:
                if not CUSTOM_CODE_RE.match(custom_code):
                    flash(
                        "Kode custom hanya boleh berisi huruf, angka, dan tanda hubung (-).",
                        "error",
                    )
                    return redirect(url_for("index"))

                if custom_code.lower() in RESERVED_CODES:
                    flash(
                        "Kode custom tidak boleh memakai nama rute aplikasi.",
                        "error",
                    )
                    return redirect(url_for("index"))

                existing = db.execute(
                    "SELECT 1 FROM links WHERE code = ?", (custom_code,)
                ).fetchone()
                if existing is not None:
                    flash(
                        "Kode custom sudah digunakan. Silakan pilih kode lain.",
                        "error",
                    )
                    return redirect(url_for("index"))
                code = custom_code
            else:
                code = generate_unique_code(db)

            created_at = datetime.now().strftime("%Y-%m-%d %H:%M")
            db.execute(
                "INSERT INTO links (code, original_url, clicks, created_at) VALUES (?, ?, 0, ?)",
                (code, original_url, created_at),
            )
            db.commit()

            short_url = url_for("redirect_to_url", kode=code, _external=True)
            flash(f"Link pendek berhasil dibuat: {short_url}", "success")
            return redirect(url_for("index"))

        links = db.execute(
            "SELECT id, code, original_url, clicks, created_at FROM links ORDER BY id DESC"
        ).fetchall()
        return render_template("index.html", links=links)

    @app.route("/hapus/<int:link_id>", methods=["POST"])
    @login_required
    def delete_link(link_id: int):
        db = get_db(app)
        result = db.execute("DELETE FROM links WHERE id = ?", (link_id,))
        db.commit()
        if result.rowcount > 0:
            flash("Link berhasil dihapus.", "info")
        else:
            flash("Link tidak ditemukan.", "error")
        return redirect(url_for("index"))

    @app.route("/<kode>")
    def redirect_to_url(kode: str):
        db = get_db(app)
        row = db.execute(
            "SELECT id, original_url FROM links WHERE code = ?", (kode,)
        ).fetchone()
        if row is None:
            abort(404)

        db.execute(
            "UPDATE links SET clicks = clicks + 1 WHERE id = ?", (row["id"],)
        )
        db.commit()
        return redirect(row["original_url"])

    @app.errorhandler(404)
    def page_not_found(_error):
        return render_template("404.html"), 404

    @app.errorhandler(CSRFError)
    def handle_csrf_error(_error):
        flash("Sesi formulir tidak valid atau kedaluwarsa. Silakan coba lagi.", "error")
        return redirect(request.referrer or url_for("login")), 400

    return app


if __name__ == "__main__":
    application = create_app()
    application.run(debug=True)
