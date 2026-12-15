import math
from datetime import datetime, timedelta, timezone

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user

from extensions import db
from models import User

auth_bp = Blueprint("auth", __name__)

MAX_FAILED_LOGINS = 5   # percobaan gagal berturut-turut sebelum akun dikunci
LOCK_MINUTES = 15       # lama akun dikunci


def _lock_minutes_left(user) -> int:
    """Sisa menit penguncian akun, atau 0 kalau akun tidak sedang terkunci."""
    if not user or not user.locked_until:
        return 0
    locked_until = user.locked_until
    if locked_until.tzinfo is None:
        locked_until = locked_until.replace(tzinfo=timezone.utc)
    seconds = (locked_until - datetime.now(timezone.utc)).total_seconds()
    return math.ceil(seconds / 60) if seconds > 0 else 0


def _register_failed_login(user) -> bool:
    """Catat login gagal. Kembalikan True kalau akun baru saja dikunci."""
    user.failed_login_attempts = (user.failed_login_attempts or 0) + 1
    locked_now = user.failed_login_attempts >= MAX_FAILED_LOGINS
    if locked_now:
        user.locked_until = datetime.now(timezone.utc) + timedelta(minutes=LOCK_MINUTES)
        user.failed_login_attempts = 0
    db.session.commit()
    return locked_now


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("admin.dashboard"))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not email or not password:
            flash("Email dan password wajib diisi.", "danger")
            return render_template("auth/login.html", email=email)

        user = User.query.filter_by(email=email).first()

        # Akun terkunci: tolak tanpa memeriksa password, termasuk kalau password-nya benar.
        minutes_left = _lock_minutes_left(user)
        if minutes_left:
            flash(f"Terlalu banyak percobaan login yang gagal. Coba lagi dalam {minutes_left} menit.", "danger")
            return render_template("auth/login.html", email=email)

        if not user or not user.check_password(password):
            if user and _register_failed_login(user):
                flash(f"Terlalu banyak percobaan login yang gagal. Akun dikunci {LOCK_MINUTES} menit.", "danger")
            else:
                flash("Email atau password salah.", "danger")
            return render_template("auth/login.html", email=email)

        if not user.is_active:
            flash("Akun Anda sedang dinonaktifkan. Hubungi Super Admin.", "danger")
            return render_template("auth/login.html", email=email)

        user.last_login_at = datetime.now(timezone.utc)
        user.failed_login_attempts = 0
        user.locked_until = None
        db.session.commit()
        login_user(user)
        flash(f"Selamat datang kembali, {user.name}!", "success")

        next_page = request.args.get("next", "")
        if next_page.startswith("/") and not next_page.startswith("//"):
            return redirect(next_page)
        return redirect(url_for("admin.dashboard"))

    return render_template("auth/login.html")


@auth_bp.route("/logout", methods=["POST"])
@login_required
def logout():
    logout_user()
    flash("Anda telah keluar dari sistem.", "info")
    return redirect(url_for("auth.login"))


@auth_bp.route("/admin/ganti-password", methods=["GET", "POST"])
@login_required
def change_password():
    if request.method == "POST":
        current_password = request.form.get("current_password", "")
        new_password = request.form.get("new_password", "")
        confirm_password = request.form.get("confirm_password", "")

        if not current_user.check_password(current_password):
            flash("Password saat ini tidak sesuai.", "danger")
            return render_template("auth/change_password.html")

        if len(new_password) < 6:
            flash("Password baru minimal 6 karakter.", "danger")
            return render_template("auth/change_password.html")

        if new_password != confirm_password:
            flash("Konfirmasi password baru tidak cocok.", "danger")
            return render_template("auth/change_password.html")

        current_user.set_password(new_password)
        db.session.commit()
        flash("Password Anda berhasil diperbarui.", "success")
        return redirect(url_for("admin.dashboard"))

    return render_template("auth/change_password.html")