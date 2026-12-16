import os
import re
import uuid
from datetime import date, datetime, timezone
from urllib.parse import urlparse

from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from werkzeug.utils import secure_filename

from decorators import super_admin_required
from extensions import db
from models import Album, Comment, Message, Official, Photo, Post, Reaction, Setting, Umkm, User
from supabase_client import SUPABASE_STORAGE_BUCKET, get_storage_client

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")

ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}
POST_CATEGORIES = ("berita", "kegiatan", "pengumuman")


def _generate_unique_slug(title: str, exclude_id: int | None = None) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-") or "artikel"
    slug = base[:200]
    counter = 2
    while True:
        query = Post.query.filter_by(slug=slug)
        if exclude_id is not None:
            query = query.filter(Post.id != exclude_id)
        if not query.first():
            return slug
        slug = f"{base[:190]}-{counter}"
        counter += 1


MIME_TYPES = {
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "webp": "image/webp",
}


def _save_image(file, subfolder: str = "posts") -> str | None:
    if not file or not file.filename:
        return None
    ext = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else ""
    if ext not in ALLOWED_EXTENSIONS:
        raise ValueError("Format foto harus PNG, JPG, JPEG, atau WEBP.")
    filename = f"{uuid.uuid4().hex}_{secure_filename(file.filename)}"

    # Saat mode automated testing lokal, simpan ke static/uploads agar tidak menyentuh bucket produksi
    if current_app.config.get("TESTING"):
        upload_dir = os.path.join(current_app.static_folder, "uploads", subfolder)
        os.makedirs(upload_dir, exist_ok=True)
        file.save(os.path.join(upload_dir, filename))
        return url_for("static", filename=f"uploads/{subfolder}/{filename}")

    storage = get_storage_client().storage
    storage_path = f"{subfolder}/{filename}"
    file_bytes = file.read()
    try:
        storage.from_(SUPABASE_STORAGE_BUCKET).upload(
            path=storage_path,
            file=file_bytes,
            file_options={"content-type": MIME_TYPES[ext]},
        )
    except Exception as err:
        raise ValueError(
            f"Gagal upload ke Supabase Storage ({err}). "
            "Pastikan SUPABASE_SECRET_KEY dan bucket 'media' sudah dikonfigurasi."
        ) from err

    return storage.from_(SUPABASE_STORAGE_BUCKET).get_public_url(storage_path)


@admin_bp.route("/")
@admin_bp.route("/dashboard")
@login_required
def dashboard():
    stats = {
        "published_posts": Post.query.filter_by(status="terbit").count(),
        "draft_posts": Post.query.filter_by(status="draft").count(),
        "total_albums": Album.query.count(),
        "total_photos": Photo.query.count(),
        "active_officials": Official.query.filter_by(is_active=True).count(),
        "total_officials": Official.query.count(),
        "total_admins": User.query.count() if current_user.is_super_admin else None,
    }
    recent_posts = Post.query.order_by(Post.created_at.desc()).limit(5).all()
    recent_albums = Album.query.order_by(Album.created_at.desc()).limit(5).all()

    return render_template(
        "admin/dashboard.html",
        stats=stats,
        recent_posts=recent_posts,
        recent_albums=recent_albums,
    )


@admin_bp.route("/users")
@login_required
@super_admin_required
def users():
    all_users = User.query.order_by(User.created_at.desc()).all()
    return render_template("admin/users.html", users=all_users)


@admin_bp.route("/users/create", methods=["POST"])
@login_required
@super_admin_required
def create_user():
    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")
    role = request.form.get("role", "admin").strip()

    if not name or not email or not password:
        flash("Nama, email, dan password wajib diisi.", "danger")
        return redirect(url_for("admin.users"))

    if len(password) < 6:
        flash("Password minimal 6 karakter.", "danger")
        return redirect(url_for("admin.users"))

    if role not in ("admin", "super_admin"):
        role = "admin"

    if User.query.filter_by(email=email).first():
        flash(f"Email {email} sudah terdaftar.", "danger")
        return redirect(url_for("admin.users"))

    new_user = User(name=name, email=email, role=role, is_active=True)
    new_user.set_password(password)
    db.session.add(new_user)
    db.session.commit()

    flash(f"Akun {role.replace('_', ' ').title()} untuk {name} berhasil dibuat.", "success")
    return redirect(url_for("admin.users"))


@admin_bp.route("/users/<int:user_id>/toggle-status", methods=["POST"])
@login_required
@super_admin_required
def toggle_user_status(user_id):
    user = User.query.get_or_404(user_id)
    if user.id == current_user.id:
        flash("Anda tidak dapat menonaktifkan akun Anda sendiri.", "warning")
        return redirect(url_for("admin.users"))

    user.is_active = not user.is_active
    db.session.commit()
    status_label = "diaktifkan" if user.is_active else "dinonaktifkan"
    flash(f"Akun {user.name} berhasil {status_label}.", "success")
    return redirect(url_for("admin.users"))


@admin_bp.route("/users/<int:user_id>/reset-password", methods=["POST"])
@login_required
@super_admin_required
def reset_user_password(user_id):
    user = User.query.get_or_404(user_id)
    new_password = request.form.get("new_password", "")

    if len(new_password) < 6:
        flash("Password baru minimal 6 karakter.", "danger")
        return redirect(url_for("admin.users"))

    user.set_password(new_password)
    user.failed_login_attempts = 0
    user.locked_until = None
    db.session.commit()
    flash(f"Password untuk akun {user.name} berhasil direset.", "success")
    return redirect(url_for("admin.users"))


# ---------- Manajemen Artikel / Berita ----------

@admin_bp.route("/posts")
@login_required
def posts():
    status_filter = request.args.get("status", "").strip()
    query = Post.query.order_by(Post.created_at.desc())
    if status_filter in ("draft", "terbit"):
        query = query.filter_by(status=status_filter)
    return render_template("admin/posts.html", posts=query.all(), status_filter=status_filter)


def _delete_interactions(target_type: str, target_id: int) -> None:
    """Hapus komentar dan reaksi milik sebuah post/album.

    Tabel comments dan reactions merujuk target lewat (target_type, target_id) tanpa
    foreign key, jadi database tidak ikut menghapusnya secara otomatis. Dipanggil
    sebelum commit agar penghapusan target dan interaksinya terjadi dalam satu transaksi.
    """
    Comment.query.filter_by(target_type=target_type, target_id=target_id).delete(
        synchronize_session=False
    )
    Reaction.query.filter_by(target_type=target_type, target_id=target_id).delete(
        synchronize_session=False
    )


def _apply_post_form(post: Post, is_new: bool) -> str | None:
    """Validasi dan terapkan data form artikel. Mengembalikan pesan error jika gagal."""
    title = request.form.get("title", "").strip()
    content = request.form.get("content", "").strip()
    category = request.form.get("category", "berita").strip()
    excerpt = request.form.get("excerpt", "").strip()
    action = request.form.get("action", "draft").strip()

    if not title or not content:
        return "Judul dan isi artikel wajib diisi."

    try:
        new_cover = _save_image(request.files.get("cover"), subfolder="posts")
    except ValueError as err:
        return str(err)

    post.title = title
    # Slug hanya dibuat ulang selama artikel belum pernah terbit. Setelah terbit, URL-nya
    # mungkin sudah dibagikan (WhatsApp, dll) sehingga tidak boleh berubah saat judul diedit.
    if is_new or not post.published_at:
        post.slug = _generate_unique_slug(title, exclude_id=None if is_new else post.id)
    post.category = category if category in POST_CATEGORIES else "berita"
    post.excerpt = (excerpt or content[:160].replace("\n", " "))[:300]
    post.content = content
    if new_cover:
        post.cover_url = new_cover

    new_status = "terbit" if action == "terbit" else "draft"
    if new_status == "terbit" and (post.status != "terbit" or not post.published_at):
        post.published_at = datetime.now(timezone.utc)
    post.status = new_status
    return None


@admin_bp.route("/posts/baru", methods=["GET", "POST"])
@login_required
def create_post():
    post = Post()
    if request.method == "POST":
        post.author_id = current_user.id
        error = _apply_post_form(post, is_new=True)
        if error:
            flash(error, "danger")
            return render_template("admin/post_form.html", post=post, is_edit=False)
        db.session.add(post)
        db.session.commit()
        msg = "Artikel berhasil diterbitkan!" if post.status == "terbit" else "Artikel disimpan sebagai draft."
        flash(msg, "success")
        return redirect(url_for("admin.posts"))

    return render_template("admin/post_form.html", post=post, is_edit=False)


@admin_bp.route("/posts/<int:post_id>/edit", methods=["GET", "POST"])
@login_required
def edit_post(post_id):
    post = Post.query.get_or_404(post_id)
    if request.method == "POST":
        error = _apply_post_form(post, is_new=False)
        if error:
            flash(error, "danger")
            return render_template("admin/post_form.html", post=post, is_edit=True)
        db.session.commit()
        flash("Artikel berhasil diperbarui.", "success")
        return redirect(url_for("admin.posts"))

    return render_template("admin/post_form.html", post=post, is_edit=True)


@admin_bp.route("/posts/<int:post_id>/toggle-status", methods=["POST"])
@login_required
def toggle_post_status(post_id):
    post = Post.query.get_or_404(post_id)
    if post.status == "terbit":
        post.status = "draft"
        flash(f"Artikel '{post.title}' dikembalikan ke draft.", "info")
    else:
        post.status = "terbit"
        if not post.published_at:
            post.published_at = datetime.now(timezone.utc)
        flash(f"Artikel '{post.title}' berhasil diterbitkan.", "success")
    db.session.commit()
    return redirect(url_for("admin.posts"))


@admin_bp.route("/posts/<int:post_id>/hapus", methods=["POST"])
@login_required
def delete_post(post_id):
    post = Post.query.get_or_404(post_id)
    title = post.title
    _delete_interactions("post", post.id)
    db.session.delete(post)
    db.session.commit()
    flash(f"Artikel '{title}' berhasil dihapus.", "info")
    return redirect(url_for("admin.posts"))


# ---------- Manajemen Galeri (Album & Foto) ----------

@admin_bp.route("/albums")
@login_required
def albums():
    all_albums = Album.query.order_by(Album.event_date.desc().nullslast(), Album.created_at.desc()).all()
    return render_template("admin/albums.html", albums=all_albums)


def _apply_album_form(album: Album) -> str | None:
    title = request.form.get("title", "").strip()
    description = request.form.get("description", "").strip()
    event_date_str = request.form.get("event_date", "").strip()

    if not title:
        return "Judul album wajib diisi."

    parsed_date = None
    if event_date_str:
        try:
            parsed_date = date.fromisoformat(event_date_str)
        except ValueError:
            return "Format tanggal acara tidak valid."

    try:
        new_cover = _save_image(request.files.get("cover"), subfolder="gallery")
    except ValueError as err:
        return str(err)

    album.title = title
    album.description = description or None
    album.event_date = parsed_date
    if new_cover:
        album.cover_url = new_cover
    return None


@admin_bp.route("/albums/baru", methods=["GET", "POST"])
@login_required
def create_album():
    album = Album()
    if request.method == "POST":
        error = _apply_album_form(album)
        if error:
            flash(error, "danger")
            return render_template("admin/album_form.html", album=album, is_edit=False)
        db.session.add(album)
        db.session.commit()
        flash(f"Album '{album.title}' berhasil dibuat. Silakan upload foto ke album ini.", "success")
        return redirect(url_for("admin.album_photos", album_id=album.id))

    return render_template("admin/album_form.html", album=album, is_edit=False)


@admin_bp.route("/albums/<int:album_id>/edit", methods=["GET", "POST"])
@login_required
def edit_album(album_id):
    album = Album.query.get_or_404(album_id)
    if request.method == "POST":
        error = _apply_album_form(album)
        if error:
            flash(error, "danger")
            return render_template("admin/album_form.html", album=album, is_edit=True)
        db.session.commit()
        flash(f"Album '{album.title}' berhasil diperbarui.", "success")
        return redirect(url_for("admin.albums"))

    return render_template("admin/album_form.html", album=album, is_edit=True)


@admin_bp.route("/albums/<int:album_id>/hapus", methods=["POST"])
@login_required
def delete_album(album_id):
    album = Album.query.get_or_404(album_id)
    title = album.title
    _delete_interactions("album", album.id)
    db.session.delete(album)
    db.session.commit()
    flash(f"Album '{title}' beserta seluruh fotonya berhasil dihapus.", "info")
    return redirect(url_for("admin.albums"))


@admin_bp.route("/albums/<int:album_id>/fotos")
@login_required
def album_photos(album_id):
    album = Album.query.get_or_404(album_id)
    return render_template("admin/album_photos.html", album=album)


@admin_bp.route("/albums/<int:album_id>/fotos/upload", methods=["POST"])
@login_required
def upload_album_photos(album_id):
    album = Album.query.get_or_404(album_id)
    files = [f for f in request.files.getlist("photos") if f and f.filename]
    caption = request.form.get("caption", "").strip() or None

    if not files:
        flash("Pilih minimal satu file foto untuk diupload.", "danger")
        return redirect(url_for("admin.album_photos", album_id=album.id))

    last_order = max((p.sort_order for p in album.photos), default=0)
    added = 0
    for idx, file in enumerate(files, start=1):
        try:
            image_url = _save_image(file, subfolder="gallery")
        except ValueError as err:
            flash(str(err), "danger")
            return redirect(url_for("admin.album_photos", album_id=album.id))

        photo = Photo(
            album_id=album.id,
            image_url=image_url,
            caption=caption,
            sort_order=last_order + idx,
        )
        db.session.add(photo)
        if not album.cover_url:
            album.cover_url = image_url
        added += 1

    db.session.commit()
    flash(f"{added} foto berhasil ditambahkan ke album '{album.title}'.", "success")
    return redirect(url_for("admin.album_photos", album_id=album.id))


@admin_bp.route("/photos/<int:photo_id>/urutan", methods=["POST"])
@login_required
def update_photo(photo_id):
    photo = Photo.query.get_or_404(photo_id)
    try:
        photo.sort_order = int(request.form.get("sort_order", photo.sort_order))
    except ValueError:
        flash("Urutan harus berupa angka.", "danger")
        return redirect(url_for("admin.album_photos", album_id=photo.album_id))

    photo.caption = request.form.get("caption", "").strip() or None
    db.session.commit()
    flash("Urutan & keterangan foto diperbarui.", "success")
    return redirect(url_for("admin.album_photos", album_id=photo.album_id))


@admin_bp.route("/photos/<int:photo_id>/hapus", methods=["POST"])
@login_required
def delete_photo(photo_id):
    photo = Photo.query.get_or_404(photo_id)
    album_id = photo.album_id
    db.session.delete(photo)
    db.session.commit()
    flash("Foto berhasil dihapus dari album.", "info")
    return redirect(url_for("admin.album_photos", album_id=album_id))


# ---------- Manajemen Struktur Perangkat ----------

@admin_bp.route("/officials")
@login_required
def officials():
    all_officials = Official.query.order_by(Official.sort_order.asc(), Official.created_at.asc()).all()
    return render_template("admin/officials.html", officials=all_officials)


def _apply_official_form(official: Official) -> str | None:
    name = request.form.get("name", "").strip()
    position = request.form.get("position", "").strip()
    phone = request.form.get("phone", "").strip() or None
    sort_order_str = request.form.get("sort_order", "0").strip()

    if not name or not position:
        return "Nama dan jabatan perangkat wajib diisi."

    try:
        sort_order = int(sort_order_str) if sort_order_str else 0
    except ValueError:
        return "Urutan tampil harus berupa angka."

    try:
        new_photo = _save_image(request.files.get("photo"), subfolder="officials")
    except ValueError as err:
        return str(err)

    official.name = name
    official.position = position
    official.phone = phone
    official.sort_order = sort_order
    if new_photo:
        official.photo_url = new_photo
    return None


@admin_bp.route("/officials/baru", methods=["GET", "POST"])
@login_required
def create_official():
    official = Official(sort_order=Official.query.count() + 1)
    if request.method == "POST":
        error = _apply_official_form(official)
        if error:
            flash(error, "danger")
            return render_template("admin/official_form.html", official=official, is_edit=False)
        db.session.add(official)
        db.session.commit()
        flash(f"Perangkat '{official.name}' berhasil ditambahkan.", "success")
        return redirect(url_for("admin.officials"))

    return render_template("admin/official_form.html", official=official, is_edit=False)


@admin_bp.route("/officials/<int:official_id>/edit", methods=["GET", "POST"])
@login_required
def edit_official(official_id):
    official = Official.query.get_or_404(official_id)
    if request.method == "POST":
        error = _apply_official_form(official)
        if error:
            flash(error, "danger")
            return render_template("admin/official_form.html", official=official, is_edit=True)
        db.session.commit()
        flash(f"Data perangkat '{official.name}' berhasil diperbarui.", "success")
        return redirect(url_for("admin.officials"))

    return render_template("admin/official_form.html", official=official, is_edit=True)


@admin_bp.route("/officials/<int:official_id>/urutan", methods=["POST"])
@login_required
def update_official_order(official_id):
    official = Official.query.get_or_404(official_id)
    try:
        official.sort_order = int(request.form.get("sort_order", official.sort_order))
    except ValueError:
        flash("Urutan harus berupa angka.", "danger")
        return redirect(url_for("admin.officials"))

    db.session.commit()
    flash(f"Urutan tampil '{official.name}' diperbarui.", "success")
    return redirect(url_for("admin.officials"))


@admin_bp.route("/officials/<int:official_id>/toggle-status", methods=["POST"])
@login_required
def toggle_official_status(official_id):
    official = Official.query.get_or_404(official_id)
    official.is_active = not official.is_active
    db.session.commit()
    status_label = "diaktifkan" if official.is_active else "dinonaktifkan"
    flash(f"Perangkat '{official.name}' berhasil {status_label}.", "success")
    return redirect(url_for("admin.officials"))


@admin_bp.route("/officials/<int:official_id>/hapus", methods=["POST"])
@login_required
def delete_official(official_id):
    official = Official.query.get_or_404(official_id)
    name = official.name
    db.session.delete(official)
    db.session.commit()
    flash(f"Perangkat '{name}' berhasil dihapus.", "info")
    return redirect(url_for("admin.officials"))


# ---------- Manajemen Profil & Info Kontak Padukuhan ----------

PROFILE_KEYS = (
    "nama_padukuhan",
    "sambutan",
    "sejarah",
    "visi",
    "misi",
    "potensi",
    "alamat",
    "whatsapp",
    "email",
    "peta_embed",
)
PROFILE_IMAGE_KEYS = (
    "sambutan_image",
    "sejarah_image",
    "visi_image",
    "misi_image",
    "potensi_image",
)


def _extract_map_url(raw: str) -> str:
    """Ambil URL src dari <iframe> atau konversi link Google Maps biasa ke format embed."""
    match = re.search(r'src=["\']([^"\']+)["\']', raw)
    url = match.group(1).strip() if match else raw.strip()

    if "maps/embed" in url or "output=embed" in url:
        return url

    # Konversi link Google Maps biasa (@lat,lng atau /place/Nama) agar bisa di-embed
    coord = re.search(r"@(-?\d+\.\d+),(-?\d+\.\d+)", url)
    if coord:
        return f"https://maps.google.com/maps?q={coord.group(1)},{coord.group(2)}&z=15&output=embed"

    place = re.search(r"/maps/place/([^/@]+)", url)
    if place:
        return f"https://maps.google.com/maps?q={place.group(1)}&z=15&output=embed"

    return url


def _clean_http_url(raw: str) -> str | None:
    """Terima hanya URL http/https yang valid. Tolak javascript:, data:, dsb.

    Mengembalikan URL bersih, atau None kalau tidak valid.
    """
    raw = raw.strip()
    try:
        parsed = urlparse(raw)
    except ValueError:
        return None
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        return None
    return raw


def _normalize_whatsapp(raw: str) -> str:
    digits = re.sub(r"[^0-9]", "", raw)
    if digits.startswith("0"):
        return "62" + digits[1:]
    return digits


def _upsert_setting(key: str, value: str | None) -> None:
    setting = db.session.get(Setting, key)
    if setting:
        setting.value = value
    else:
        db.session.add(Setting(key=key, value=value))


@admin_bp.route("/profil", methods=["GET", "POST"])
@login_required
def profil():
    all_keys = PROFILE_KEYS + PROFILE_IMAGE_KEYS
    if request.method == "POST":
        for key in PROFILE_KEYS:
            value = request.form.get(key, "").strip()
            if key == "whatsapp" and value:
                value = _normalize_whatsapp(value)
            elif key == "peta_embed" and value:
                value = _extract_map_url(value)
                if "maps.app.goo.gl" in value or "goo.gl/maps" in value:
                    flash(
                        "Link pendek (maps.app.goo.gl) diblokir oleh iframe. "
                        "Gunakan menu Bagikan -> Sematkan peta (Embed a map) di Google Maps.",
                        "warning",
                    )
            _upsert_setting(key, value or None)

        for img_key in PROFILE_IMAGE_KEYS:
            if request.form.get(f"remove_{img_key}") == "1":
                _upsert_setting(img_key, None)
            try:
                uploaded_url = _save_image(request.files.get(img_key), subfolder="profil")
            except ValueError as err:
                db.session.rollback()
                flash(str(err), "danger")
                data = {k: request.form.get(k, "") for k in PROFILE_KEYS}
                return render_template("admin/profil.html", data=data)
            if uploaded_url:
                _upsert_setting(img_key, uploaded_url)

        db.session.commit()
        flash("Profil dan info kontak padukuhan berhasil disimpan.", "success")
        return redirect(url_for("admin.profil"))

    data = {s.key: s.value or "" for s in Setting.query.filter(Setting.key.in_(all_keys)).all()}
    return render_template("admin/profil.html", data=data)


# ---------- Manajemen UMKM Warga ----------

@admin_bp.route("/umkm")
@login_required
def umkm():
    all_umkm = Umkm.query.order_by(Umkm.created_at.desc()).all()
    return render_template("admin/umkm.html", umkm_list=all_umkm)


def _apply_umkm_form(item: Umkm) -> str | None:
    name = request.form.get("name", "").strip()
    owner_name = request.form.get("owner_name", "").strip() or None
    category = request.form.get("category", "").strip() or None
    description = request.form.get("description", "").strip() or None
    whatsapp_raw = request.form.get("whatsapp", "").strip()
    maps_url = request.form.get("maps_url", "").strip() or None

    if not name:
        return "Nama usaha UMKM wajib diisi."

    if maps_url:
        maps_url = _clean_http_url(maps_url)
        if not maps_url:
            return "Link Google Maps harus diawali http:// atau https://."

    try:
        new_photo = _save_image(request.files.get("photo"), subfolder="umkm")
    except ValueError as err:
        return str(err)

    item.name = name
    item.owner_name = owner_name
    item.category = category
    item.description = description
    item.whatsapp = _normalize_whatsapp(whatsapp_raw) if whatsapp_raw else None
    item.maps_url = maps_url
    if new_photo:
        item.photo_url = new_photo
    return None


@admin_bp.route("/umkm/baru", methods=["GET", "POST"])
@login_required
def create_umkm():
    item = Umkm()
    if request.method == "POST":
        error = _apply_umkm_form(item)
        if error:
            flash(error, "danger")
            return render_template("admin/umkm_form.html", item=item, is_edit=False)
        db.session.add(item)
        db.session.commit()
        flash(f"UMKM '{item.name}' berhasil ditambahkan.", "success")
        return redirect(url_for("admin.umkm"))

    return render_template("admin/umkm_form.html", item=item, is_edit=False)


@admin_bp.route("/umkm/<int:umkm_id>/edit", methods=["GET", "POST"])
@login_required
def edit_umkm(umkm_id):
    item = Umkm.query.get_or_404(umkm_id)
    if request.method == "POST":
        error = _apply_umkm_form(item)
        if error:
            flash(error, "danger")
            return render_template("admin/umkm_form.html", item=item, is_edit=True)
        db.session.commit()
        flash(f"Data UMKM '{item.name}' berhasil diperbarui.", "success")
        return redirect(url_for("admin.umkm"))

    return render_template("admin/umkm_form.html", item=item, is_edit=True)


@admin_bp.route("/umkm/<int:umkm_id>/toggle-status", methods=["POST"])
@login_required
def toggle_umkm_status(umkm_id):
    item = Umkm.query.get_or_404(umkm_id)
    item.is_active = not item.is_active
    db.session.commit()
    status_label = "diaktifkan" if item.is_active else "dinonaktifkan"
    flash(f"UMKM '{item.name}' berhasil {status_label}.", "success")
    return redirect(url_for("admin.umkm"))


@admin_bp.route("/umkm/<int:umkm_id>/hapus", methods=["POST"])
@login_required
def delete_umkm(umkm_id):
    item = Umkm.query.get_or_404(umkm_id)
    name = item.name
    db.session.delete(item)
    db.session.commit()
    flash(f"UMKM '{name}' berhasil dihapus.", "info")
    return redirect(url_for("admin.umkm"))


@admin_bp.route("/comments/<int:comment_id>/hapus", methods=["POST"])
@login_required
def delete_comment(comment_id):
    comment = Comment.query.get_or_404(comment_id)
    target_type, target_id = comment.target_type, comment.target_id
    db.session.delete(comment)
    db.session.commit()
    flash("Komentar berhasil dihapus.", "info")

    if target_type == "post":
        post = db.session.get(Post, target_id)
        if post:
            return redirect(url_for("public.post_detail", slug=post.slug) + "#interaksi")
    elif target_type == "album":
        return redirect(url_for("public.album_detail", album_id=target_id) + "#interaksi")
    return redirect(url_for("admin.dashboard"))


# ---------- Manajemen Pesan Masuk Pengunjung ----------

@admin_bp.route("/messages")
@login_required
def messages():
    status_filter = request.args.get("status", "").strip()
    query = Message.query.order_by(Message.is_read.asc(), Message.created_at.desc())
    if status_filter == "belum":
        query = query.filter_by(is_read=False)
    elif status_filter == "dibaca":
        query = query.filter_by(is_read=True)
    unread_count = Message.query.filter_by(is_read=False).count()
    return render_template(
        "admin/messages.html",
        messages=query.all(),
        status_filter=status_filter,
        unread_count=unread_count,
    )


@admin_bp.route("/messages/<int:message_id>/toggle-read", methods=["POST"])
@login_required
def toggle_message_read(message_id):
    msg = Message.query.get_or_404(message_id)
    msg.is_read = not msg.is_read
    db.session.commit()
    label = "sudah dibaca" if msg.is_read else "belum dibaca"
    flash(f"Pesan dari {msg.name} ditandai {label}.", "success")
    return redirect(url_for("admin.messages"))


@admin_bp.route("/messages/<int:message_id>/hapus", methods=["POST"])
@login_required
def delete_message(message_id):
    msg = Message.query.get_or_404(message_id)
    db.session.delete(msg)
    db.session.commit()
    flash("Pesan berhasil dihapus.", "info")
    return redirect(url_for("admin.messages"))


# ---------- Pengaturan Umum Situs (khusus Super Admin) ----------

SITE_SETTING_KEYS = ("nama_padukuhan", "tagline", "footer_text")


@admin_bp.route("/pengaturan", methods=["GET", "POST"])
@login_required
@super_admin_required
def settings():
    if request.method == "POST":
        for key in SITE_SETTING_KEYS:
            value = request.form.get(key, "").strip()
            _upsert_setting(key, value or None)
        db.session.commit()
        flash("Pengaturan umum situs berhasil disimpan.", "success")
        return redirect(url_for("admin.settings"))

    data = {s.key: s.value or "" for s in Setting.query.filter(Setting.key.in_(SITE_SETTING_KEYS)).all()}
    return render_template("admin/settings.html", data=data)