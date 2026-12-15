from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from extensions import db


def now_col():
    return db.Column(db.DateTime(timezone=True), nullable=False, server_default=db.func.now())


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(150), nullable=False, unique=True)
    password_hash = db.Column(db.Text, nullable=False)
    role = db.Column(db.String(20), nullable=False, default="admin")
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    last_login_at = db.Column(db.DateTime(timezone=True))
    failed_login_attempts = db.Column(db.Integer, nullable=False, default=0, server_default="0")
    locked_until = db.Column(db.DateTime(timezone=True))
    created_at = now_col()

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    @property
    def is_super_admin(self):
        return self.role == "super_admin"


class Post(db.Model):
    __tablename__ = "posts"

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    slug = db.Column(db.String(220), nullable=False, unique=True)
    excerpt = db.Column(db.String(300))
    content = db.Column(db.Text, nullable=False)
    cover_url = db.Column(db.Text)
    category = db.Column(db.String(20), nullable=False, default="berita")
    status = db.Column(db.String(10), nullable=False, default="draft")
    published_at = db.Column(db.DateTime(timezone=True))
    author_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    created_at = now_col()
    updated_at = db.Column(
        db.DateTime(timezone=True), nullable=False,
        server_default=db.func.now(), onupdate=db.func.now(),
    )

    author = db.relationship("User")


class Album(db.Model):
    __tablename__ = "albums"

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text)
    cover_url = db.Column(db.Text)
    event_date = db.Column(db.Date)
    created_at = now_col()

    photos = db.relationship(
        "Photo", backref="album", order_by="Photo.sort_order",
        cascade="all, delete-orphan", passive_deletes=True,
    )


class Photo(db.Model):
    __tablename__ = "photos"

    id = db.Column(db.Integer, primary_key=True)
    album_id = db.Column(db.Integer, db.ForeignKey("albums.id", ondelete="CASCADE"), nullable=False)
    image_url = db.Column(db.Text, nullable=False)
    caption = db.Column(db.String(200))
    sort_order = db.Column(db.Integer, nullable=False, default=0)
    created_at = now_col()


class Official(db.Model):
    __tablename__ = "officials"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    position = db.Column(db.String(100), nullable=False)
    photo_url = db.Column(db.Text)
    phone = db.Column(db.String(20))
    sort_order = db.Column(db.Integer, nullable=False, default=0)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = now_col()


class Setting(db.Model):
    __tablename__ = "settings"

    key = db.Column(db.String(50), primary_key=True)
    value = db.Column(db.Text)
    updated_at = db.Column(
        db.DateTime(timezone=True), nullable=False,
        server_default=db.func.now(), onupdate=db.func.now(),
    )


class Umkm(db.Model):
    __tablename__ = "umkm"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), nullable=False)
    owner_name = db.Column(db.String(100))
    category = db.Column(db.String(50))
    description = db.Column(db.Text)
    photo_url = db.Column(db.Text)
    whatsapp = db.Column(db.String(20))
    maps_url = db.Column(db.Text)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = now_col()


class Message(db.Model):
    __tablename__ = "messages"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    contact = db.Column(db.String(100))
    message = db.Column(db.Text, nullable=False)
    is_read = db.Column(db.Boolean, nullable=False, default=False)
    created_at = now_col()


class Comment(db.Model):
    __tablename__ = "comments"

    id = db.Column(db.Integer, primary_key=True)
    target_type = db.Column(db.String(20), nullable=False)  # 'post' atau 'album'
    target_id = db.Column(db.Integer, nullable=False, index=True)
    author_name = db.Column(db.String(100), nullable=False)
    content = db.Column(db.Text, nullable=False)
    created_at = now_col()


class Reaction(db.Model):
    __tablename__ = "reactions"
    __table_args__ = (
        db.UniqueConstraint("target_type", "target_id", "visitor_key", name="uq_reaction_visitor"),
    )

    id = db.Column(db.Integer, primary_key=True)
    target_type = db.Column(db.String(20), nullable=False)  # 'post' atau 'album'
    target_id = db.Column(db.Integer, nullable=False, index=True)
    visitor_key = db.Column(db.String(64), nullable=False)
    reaction_type = db.Column(db.String(10), nullable=False)  # 'like' atau 'dislike'
    created_at = now_col()