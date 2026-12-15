"""Perlindungan spam sederhana untuk form publik (komentar dan kontak).

Tanpa state di server, jadi aman dipakai di Vercel (serverless):
- Honeypot: field tersembunyi yang tidak akan diisi manusia, tetapi sering diisi bot.
- Token waktu: ditandatangani dengan SECRET_KEY, membuktikan form benar-benar
  dirender oleh server dan tidak dikirim terlalu cepat setelah dimuat.
"""
import time

from flask import current_app, request
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

HONEYPOT_FIELD = "hp_field"
TOKEN_FIELD = "form_token"
MIN_SECONDS = 3            # form yang dikirim lebih cepat dari ini dianggap bot
MAX_SECONDS = 6 * 60 * 60  # token lebih tua dari ini dianggap kedaluwarsa

FORM_ERRORS = {
    "too_fast": "Formulir dikirim terlalu cepat. Tunggu sebentar lalu coba lagi.",
    "expired": "Formulir sudah kedaluwarsa. Muat ulang halaman lalu coba lagi.",
    "invalid": "Formulir tidak valid. Muat ulang halaman lalu coba lagi.",
}


def _serializer():
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt="antispam-form")


def make_form_token() -> str:
    return _serializer().dumps("form")


def check_form() -> str:
    """Kembalikan "ok", "bot" (honeypot terisi), "too_fast", "expired", atau "invalid"."""
    if request.form.get(HONEYPOT_FIELD, "").strip():
        return "bot"

    token = request.form.get(TOKEN_FIELD, "")
    try:
        _, issued_at = _serializer().loads(token, max_age=MAX_SECONDS, return_timestamp=True)
    except SignatureExpired:
        return "expired"
    except BadSignature:
        return "invalid"

    if time.time() - issued_at.timestamp() < MIN_SECONDS:
        return "too_fast"
    return "ok"


def init_antispam(app):
    app.jinja_env.globals["form_token"] = make_form_token