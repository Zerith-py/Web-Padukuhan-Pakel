from functools import wraps
from flask import abort, flash, redirect, url_for
from flask_login import current_user


def super_admin_required(f):
    """Membatasi akses route hanya untuk pengguna dengan role super_admin."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated:
            return redirect(url_for("auth.login"))
        if not current_user.is_super_admin:
            flash("Akses ditolak. Fitur ini hanya untuk Super Admin.", "danger")
            abort(403)
        return f(*args, **kwargs)
    return decorated_function
