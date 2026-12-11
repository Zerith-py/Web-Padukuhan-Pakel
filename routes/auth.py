from datetime import datetime, timezone

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user

from extensions import db
from models import User

auth_bp = Blueprint("auth", __name__)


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
        if not user or not user.check_password(password):
            flash("Email atau password salah.", "danger")
            return render_template("auth/login.html", email=email)

        if not user.is_active:
            flash("Akun Anda sedang dinonaktifkan. Hubungi Super Admin.", "danger")
            return render_template("auth/login.html", email=email)

        user.last_login_at = datetime.now(timezone.utc)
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
