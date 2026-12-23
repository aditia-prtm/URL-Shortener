import re
import sqlite3

import pytest

from app import create_app


def extract_csrf_token(html: str) -> str:
    match = re.search(r'name="csrf_token"\s+value="([^"]+)"', html)
    assert match is not None, "CSRF token tidak ditemukan di HTML"
    return match.group(1)


@pytest.fixture()
def app(tmp_path):
    db_file = tmp_path / "test_links.db"
    test_app = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test-secret-key",
            "ADMIN_PASSWORD": "rahasia-test",
            "DATABASE": str(db_file),
        }
    )
    return test_app


@pytest.fixture()
def client(app):
    return app.test_client()


def login_admin(client, password="rahasia-test"):
    page = client.get("/login")
    token = extract_csrf_token(page.get_data(as_text=True))
    return client.post(
        "/login",
        data={"password": password, "csrf_token": token},
        follow_redirects=True,
    )


def test_akses_tanpa_login_ditolak(client):
    res_home = client.get("/")
    assert res_home.status_code == 302
    assert "/login" in res_home.headers["Location"]

    # Ambil CSRF token dari halaman login agar request POST tidak ditolak oleh CSRF dulu
    login_page = client.get("/login")
    token = extract_csrf_token(login_page.get_data(as_text=True))

    res_create = client.post(
        "/",
        data={"original_url": "https://example.com", "csrf_token": token},
    )
    assert res_create.status_code == 302
    assert "/login" in res_create.headers["Location"]

    res_delete = client.post("/hapus/1", data={"csrf_token": token})
    assert res_delete.status_code == 302
    assert "/login" in res_delete.headers["Location"]


def test_buat_link_dan_redirect_publik(app, client):
    login_res = login_admin(client)
    assert "Berhasil login" in login_res.get_data(as_text=True)

    # Buat link otomatis (kode 6 karakter)
    dashboard = client.get("/")
    token = extract_csrf_token(dashboard.get_data(as_text=True))
    res_auto = client.post(
        "/",
        data={
            "original_url": "https://www.python.org/downloads/",
            "custom_code": "",
            "csrf_token": token,
        },
        follow_redirects=True,
    )
    body_auto = res_auto.get_data(as_text=True)
    assert "Link pendek berhasil dibuat" in body_auto

    with sqlite3.connect(app.config["DATABASE"]) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT * FROM links").fetchone()
        assert row is not None
        assert len(row["code"]) == 6
        assert row["code"].isalnum()
        assert row["clicks"] == 0
        auto_code = row["code"]

    # Logout, lalu pastikan redirect tetap bisa diakses publik dan menambah klik
    token_logout = extract_csrf_token(body_auto)
    client.post("/logout", data={"csrf_token": token_logout})

    res_redirect = client.get(f"/{auto_code}")
    assert res_redirect.status_code == 302
    assert res_redirect.headers["Location"] == "https://www.python.org/downloads/"

    with sqlite3.connect(app.config["DATABASE"]) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT clicks FROM links WHERE code = ?", (auto_code,)
        ).fetchone()
        assert row["clicks"] == 1


def test_url_tidak_valid_ditolak(app, client):
    login_admin(client)

    for bad_url in ["ftp://example.com", "javascript:alert(1)", "example.com", "http://"]:
        dashboard = client.get("/")
        token = extract_csrf_token(dashboard.get_data(as_text=True))
        res = client.post(
            "/",
            data={"original_url": bad_url, "csrf_token": token},
            follow_redirects=True,
        )
        assert "URL tidak valid" in res.get_data(as_text=True)

    with sqlite3.connect(app.config["DATABASE"]) as conn:
        count = conn.execute("SELECT COUNT(*) FROM links").fetchone()[0]
        assert count == 0


def test_kode_custom_bentrok_dan_tidak_valid(app, client):
    login_admin(client)

    # Buat link dengan kode custom valid
    dashboard = client.get("/")
    token = extract_csrf_token(dashboard.get_data(as_text=True))
    res_ok = client.post(
        "/",
        data={
            "original_url": "https://flask.palletsprojects.com/",
            "custom_code": "flask-docs",
            "csrf_token": token,
        },
        follow_redirects=True,
    )
    assert "Link pendek berhasil dibuat" in res_ok.get_data(as_text=True)

    # Coba kode yang sama (bentrok)
    token = extract_csrf_token(res_ok.get_data(as_text=True))
    res_dup = client.post(
        "/",
        data={
            "original_url": "https://example.com/",
            "custom_code": "flask-docs",
            "csrf_token": token,
        },
        follow_redirects=True,
    )
    assert "Kode custom sudah digunakan" in res_dup.get_data(as_text=True)

    # Coba kode yang bentrok dengan route aplikasi
    for reserved in ["login", "logout", "hapus", "static"]:
        token = extract_csrf_token(client.get("/").get_data(as_text=True))
        res_reserved = client.post(
            "/",
            data={
                "original_url": "https://example.com/",
                "custom_code": reserved,
                "csrf_token": token,
            },
            follow_redirects=True,
        )
        assert "tidak boleh memakai nama rute aplikasi" in res_reserved.get_data(
            as_text=True
        )

    # Coba kode dengan karakter terlarang
    token = extract_csrf_token(client.get("/").get_data(as_text=True))
    res_bad_char = client.post(
        "/",
        data={
            "original_url": "https://example.com/",
            "custom_code": "kode_salah!",
            "csrf_token": token,
        },
        follow_redirects=True,
    )
    assert "Hanya huruf, angka, dan tanda hubung" in res_bad_char.get_data(
        as_text=True
    ) or "hanya boleh berisi huruf, angka, dan tanda hubung" in res_bad_char.get_data(
        as_text=True
    )


def test_404_dan_hapus_link_dan_csrf(app, client):
    # Halaman 404 saat kode tidak ada
    res_404 = client.get("/tidak-ada-999")
    assert res_404.status_code == 404
    assert "Link Tidak Ditemukan" in res_404.get_data(as_text=True)

    # Request POST tanpa CSRF token ditolak (400)
    res_no_csrf = client.post("/login", data={"password": "rahasia-test"})
    assert res_no_csrf.status_code == 400

    # Hapus link setelah login
    login_admin(client)
    token = extract_csrf_token(client.get("/").get_data(as_text=True))
    client.post(
        "/",
        data={
            "original_url": "https://example.org",
            "custom_code": "hapus-aku",
            "csrf_token": token,
        },
        follow_redirects=True,
    )

    with sqlite3.connect(app.config["DATABASE"]) as conn:
        link_id = conn.execute(
            "SELECT id FROM links WHERE code = 'hapus-aku'"
        ).fetchone()[0]

    token = extract_csrf_token(client.get("/").get_data(as_text=True))
    res_del = client.post(
        f"/hapus/{link_id}",
        data={"csrf_token": token},
        follow_redirects=True,
    )
    assert "Link berhasil dihapus" in res_del.get_data(as_text=True)
    assert client.get("/hapus-aku").status_code == 404
