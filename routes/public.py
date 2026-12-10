from flask import Blueprint, abort, render_template, request
from models import Album, Official, Post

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
    query = Post.query.filter_by(status="terbit").order_by(
        Post.published_at.desc().nullslast(), Post.created_at.desc()
    )
    if kategori in ("berita", "kegiatan", "pengumuman"):
        query = query.filter_by(category=kategori)
    return render_template("public/posts.html", posts=query.all(), kategori=kategori)


@public_bp.route("/berita/<slug>")
def post_detail(slug):
    post = Post.query.filter_by(slug=slug, status="terbit").first()
    if not post:
        abort(404)
    return render_template("public/post_detail.html", post=post)


@public_bp.route("/galeri")
def albums():
    all_albums = Album.query.order_by(
        Album.event_date.desc().nullslast(), Album.created_at.desc()
    ).all()
    return render_template("public/albums.html", albums=all_albums)


@public_bp.route("/galeri/<int:album_id>")
def album_detail(album_id):
    album = Album.query.get_or_404(album_id)
    return render_template("public/album_detail.html", album=album)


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