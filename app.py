import os
from datetime import date, datetime, timedelta, timezone

import click
from dotenv import load_dotenv

load_dotenv()  # harus sebelum import modul lokal yang membaca environment

from flask import Flask, jsonify
from flask_login import current_user, login_required
from flask_wtf import CSRFProtect
from sqlalchemy.pool import NullPool

from antispam import init_antispam
from extensions import db, login_manager
from models import Setting, User
from routes.admin import admin_bp
from routes.auth import auth_bp
from routes.public import public_bp
from supabase_client import SUPABASE_REST_URL, supabase

csrf = CSRFProtect()

BULAN = [
    "Januari", "Februari", "Maret", "April", "Mei", "Juni",
    "Juli", "Agustus", "September", "Oktober", "November", "Desember",
]
WIB = timezone(timedelta(hours=7))
MIN_PASSWORD = 6


def create_app():
    app = Flask(__name__)

    # ---------- Konfigurasi wajib (gagal jelas kalau kosong) ----------
    secret_key = os.getenv("SECRET_KEY")
    database_url = os.getenv("DATABASE_URL")
    if not secret_key or not database_url:
        raise RuntimeError(
            "SECRET_KEY dan DATABASE_URL wajib diisi "
            "(file .env di lokal, atau Environment Variables di Vercel)."
        )

    if database_url.startswith("postgres://"):
        database_url = database_url.replace("postgres://", "postgresql+psycopg2://", 1)
    elif database_url.startswith("postgresql://"):
        database_url = database_url.replace("postgresql://", "postgresql+psycopg2://", 1)

    app.config.update(
        SECRET_KEY=secret_key,
        SQLALCHEMY_DATABASE_URI=database_url,
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        # Supabase transaction pooler + serverless: jangan pakai pool bawaan
        SQLALCHEMY_ENGINE_OPTIONS={"poolclass": NullPool},
        # Keamanan cookie sesi
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=bool(os.getenv("VERCEL")),  # HTTPS-only saat di Vercel
    )

    # ---------- Ekstensi ----------
    db.init_app(app)
    login_manager.init_app(app)
    csrf.init_app(app)

    login_manager.login_view = "auth.login"
    login_manager.login_message = "Silakan login terlebih dahulu."
    login_manager.login_message_category = "info"

    @login_manager.user_loader
    def load_user(user_id):
        user = db.session.get(User, int(user_id))
        # akun yang dinonaktifkan otomatis kehilangan sesi
        return user if user and user.is_active else None

    # ---------- Blueprint ----------
    app.register_blueprint(public_bp)  # homepage "/" ada di sini
    app.register_blueprint(auth_bp)
    app.register_blueprint(admin_bp)
    init_antispam(app)

    # ---------- Data situs untuk semua template ----------
    @app.context_processor
    def inject_site():
        try:
            return {"site": {s.key: s.value for s in Setting.query.all()}}
        except Exception:
            db.session.rollback()
            return {"site": {}}

    # ---------- Filter tanggal Bahasa Indonesia ----------
    @app.template_filter("tgl")
    def tgl(value):
        if not value:
            return ""
        if isinstance(value, datetime):
            if value.tzinfo is None:
                value = value.replace(tzinfo=timezone.utc)
            value = value.astimezone(WIB)
        elif not isinstance(value, date):
            return str(value)
        return f"{value.day} {BULAN[value.month - 1]} {value.year}"

    # ---------- Health check (khusus super admin) ----------
    @app.route("/health/supabase")
    @login_required
    def health_supabase():
        if current_user.role != "super_admin":
            return jsonify({"status": "forbidden"}), 403
        return jsonify({
            "status": "ok",
            "supabase_url": str(supabase.supabase_url),
            "supabase_rest_url": SUPABASE_REST_URL,
        })

    # ---------- Perintah CLI ----------
    @app.cli.command("init-db")
    def init_db_command():
        """Membuat tabel yang belum ada (tabel utama sebaiknya lewat SQL)."""
        db.create_all()
        click.echo("Tabel yang belum ada berhasil dibuat.")

    @app.cli.command("create-super-admin")
    @click.option("--name", prompt="Nama lengkap", help="Nama Super Admin")
    @click.option("--email", prompt="Email", help="Email login Super Admin")
    @click.option(
        "--password", prompt=True, hide_input=True,
        confirmation_prompt=True, help="Password Super Admin",
    )
    def create_super_admin_command(name, email, password):
        """Membuat akun Super Admin awal."""
        email = email.strip().lower()
        if len(password) < MIN_PASSWORD:
            click.echo(f"Error: Password minimal {MIN_PASSWORD} karakter.")
            return

        if User.query.filter_by(email=email).first():
            click.echo(f"Error: Email {email} sudah terdaftar.")
            return

        user = User(name=name.strip(), email=email, role="super_admin", is_active=True)
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        click.echo(f"Super Admin '{user.name}' ({user.email}) berhasil dibuat.")

    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=True)