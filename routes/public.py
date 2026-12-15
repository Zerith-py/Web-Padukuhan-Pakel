import uuid

from flask import Blueprint, abort, flash, redirect, render_template, request, session, url_for

from antispam import FORM_ERRORS, check_form
from extensions import db
from models import Album, Comment, Message, Official, Post, Reaction, Umkm

public_bp = Blueprint("public", __name__)


@public_bp.route("/")
def home():
    posts = (
        Post.query.filter_by(status="terbit")
        .order_by(Post.published_at.desc().nullslast(), Post.created_at.desc())
        .limit(3)
        .all()
    )

    albums = (
        Album.query.order_by(Album.event_date.desc().nullslast(), Album.created_at.desc())
        .limit(4)
        .all()
    )
    return render_template("public/home.html", posts=posts, albums=albums)


@public_bp.route("/berita")
def posts():
    kategori = request.args.get("kategori", "").strip()
    q = request.args.get("q", "").strip()
    query = Post.query.filter_by(status="terbit").order_by(
        Post.published_at.desc().nullslast(), Post.created_at.desc()
    )
    if kategori in ("berita", "kegiatan", "pengumuman"):
        query = query.filter_by(category=kategori)
    if q:
        pattern = f"%{q}%"
        query = query.filter(db.or_(Post.title.ilike(pattern), Post.content.ilike(pattern)))
    return render_template("public/posts.html", posts=query.all(), kategori=kategori, q=q)


def _get_target_url(target_type: str, target_id: int) -> str:
    if target_type == "post":
        post = Post.query.filter_by(id=target_id, status="terbit").first_or_404()
        return url_for("public.post_detail", slug=post.slug)
    if target_type == "album":
        Album.query.get_or_404(target_id)
        return url_for("public.album_detail", album_id=target_id)
    abort(404)


def _get_interactions(target_type: str, target_id: int) -> dict:
    likes = Reaction.query.filter_by(
        target_type=target_type, target_id=target_id, reaction_type="like"
    ).count()
    dislikes = Reaction.query.filter_by(
        target_type=target_type, target_id=target_id, reaction_type="dislike"
    ).count()

    visitor_key = session.get("visitor_key")
    user_reaction = None
    if visitor_key:
        existing = Reaction.query.filter_by(
            target_type=target_type, target_id=target_id, visitor_key=visitor_key
        ).first()
        if existing:
            user_reaction = existing.reaction_type

    comments = (
        Comment.query.filter_by(target_type=target_type, target_id=target_id)
        .order_by(Comment.created_at.desc())
        .all()
    )
    return {
        "likes": likes,
        "dislikes": dislikes,
        "user_reaction": user_reaction,
        "comments": comments,
    }


@public_bp.route("/berita/<slug>")
def post_detail(slug):
    post = Post.query.filter_by(slug=slug, status="terbit").first()
    if not post:
        abort(404)
    return render_template(
        "public/post_detail.html",
        post=post,
        interactions=_get_interactions("post", post.id),
    )


@public_bp.route("/galeri")
def albums():
    all_albums = Album.query.order_by(
        Album.event_date.desc().nullslast(), Album.created_at.desc()
    ).all()
    return render_template("public/albums.html", albums=all_albums)


@public_bp.route("/galeri/<int:album_id>")
def album_detail(album_id):
    album = Album.query.get_or_404(album_id)
    return render_template(
        "public/album_detail.html",
        album=album,
        interactions=_get_interactions("album", album.id),
    )


@public_bp.route("/interaksi/<target_type>/<int:target_id>/react", methods=["POST"])
def react(target_type, target_id):
    target_url = _get_target_url(target_type, target_id)
    reaction_type = request.form.get("reaction_type", "").strip()
    if reaction_type not in ("like", "dislike"):
        abort(400)

    visitor_key = session.get("visitor_key")
    if not visitor_key:
        visitor_key = uuid.uuid4().hex
        session["visitor_key"] = visitor_key

    existing = Reaction.query.filter_by(
        target_type=target_type, target_id=target_id, visitor_key=visitor_key
    ).first()

    if existing:
        if existing.reaction_type == reaction_type:
            db.session.delete(existing)
        else:
            existing.reaction_type = reaction_type
    else:
        db.session.add(
            Reaction(
                target_type=target_type,
                target_id=target_id,
                visitor_key=visitor_key,
                reaction_type=reaction_type,
            )
        )

    db.session.commit()
    return redirect(target_url + "#interaksi")


@public_bp.route("/interaksi/<target_type>/<int:target_id>/komentar", methods=["POST"])
def add_comment(target_type, target_id):
    target_url = _get_target_url(target_type, target_id)

    verdict = check_form()
    if verdict == "bot":
        # Pura-pura sukses supaya bot tidak tahu bahwa dirinya ditolak.
        flash("Komentar Anda berhasil dikirim.", "success")
        return redirect(target_url + "#interaksi")
    if verdict != "ok":
        flash(FORM_ERRORS[verdict], "danger")
        return redirect(target_url + "#interaksi")

    author_name = request.form.get("author_name", "").strip()
    content = request.form.get("content", "").strip()

    if not author_name or not content:
        flash("Nama dan isi komentar wajib diisi.", "danger")
        return redirect(target_url + "#interaksi")

    db.session.add(
        Comment(
            target_type=target_type,
            target_id=target_id,
            author_name=author_name[:100],
            content=content[:1000],
        )
    )
    db.session.commit()
    flash("Komentar Anda berhasil dikirim.", "success")
    return redirect(target_url + "#interaksi")


@public_bp.route("/perangkat")
def officials():
    all_officials = (
        Official.query.filter_by(is_active=True)
        .order_by(Official.sort_order.asc(), Official.created_at.asc())
        .all()
    )
    return render_template("public/officials.html", officials=all_officials)


@public_bp.route("/profil")
def profil():
    return render_template("public/profil.html")


@public_bp.route("/umkm")
def umkm():
    kategori = request.args.get("kategori", "").strip()
    base_query = Umkm.query.filter_by(is_active=True)
    categories = sorted({u.category for u in base_query.all() if u.category})
    if kategori:
        base_query = base_query.filter_by(category=kategori)
    items = base_query.order_by(Umkm.created_at.desc()).all()
    return render_template("public/umkm.html", umkm_list=items, categories=categories, kategori=kategori)


@public_bp.route("/kontak", methods=["GET", "POST"])
def kontak():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        contact = request.form.get("contact", "").strip() or None
        message_text = request.form.get("message", "").strip()

        verdict = check_form()
        if verdict == "bot":
            flash("Terima kasih! Pesan atau saran Anda sudah terkirim.", "success")
            return redirect(url_for("public.kontak"))
        if verdict != "ok":
            flash(FORM_ERRORS[verdict], "danger")
            return render_template("public/kontak.html", name=name, contact=contact or "", message=message_text)

        if not name or not message_text:
            flash("Nama dan isi pesan wajib diisi.", "danger")
            return render_template("public/kontak.html", name=name, contact=contact or "", message=message_text)

        db.session.add(
            Message(
                name=name[:100],
                contact=contact[:100] if contact else None,
                message=message_text[:2000],
                is_read=False,
            )
        )
        db.session.commit()
        flash("Terima kasih! Pesan atau saran Anda sudah terkirim.", "success")
        return redirect(url_for("public.kontak"))

    return render_template("public/kontak.html")