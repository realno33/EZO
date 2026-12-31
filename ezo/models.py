import secrets
from datetime import datetime, timedelta, timezone

from flask_login import UserMixin
from sqlalchemy import func, select
from werkzeug.security import check_password_hash, generate_password_hash

from . import db, login_manager

EPHEMERAL_LIFETIME = timedelta(hours=24)
KINDS = ("question", "notes", "exam", "other")


def now():
    """Everything is stored and compared in UTC."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Membership(db.Model):
    user_id = db.Column(db.ForeignKey("user.id", ondelete="CASCADE"), primary_key=True)
    course_id = db.Column(db.ForeignKey("course.id", ondelete="CASCADE"), primary_key=True)
    joined_at = db.Column(db.DateTime, default=now, nullable=False)


class User(db.Model, UserMixin):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(30), unique=True, nullable=False)
    email = db.Column(db.String(200), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    session_key = db.Column(db.String(32), nullable=False,
                            default=lambda: secrets.token_hex(16))
    verified = db.Column(db.Boolean, default=False, nullable=False)
    banned = db.Column(db.Boolean, default=False, nullable=False)
    bio = db.Column(db.String(300), default="", nullable=False)
    avatar_key = db.Column(db.String(80))
    seen_replies_at = db.Column(db.DateTime, default=now, nullable=False)
    is_moderator = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=now, nullable=False)
    courses = db.relationship("Course", secondary="membership",
                              back_populates="members", order_by="Course.name")

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)
        self.session_key = secrets.token_hex(16)  # logs out every other device

    def get_id(self):
        return f"{self.id}:{self.session_key}"

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


@login_manager.user_loader
def load_user(value):
    user_id, _, key = value.partition(":")
    user = db.session.get(User, int(user_id)) if user_id.isdigit() else None
    if user and not user.banned and secrets.compare_digest(user.session_key, key):
        return user
    return None


class Course(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), unique=True, nullable=False)
    faculty = db.Column(db.String(80), nullable=False)
    created_at = db.Column(db.DateTime, default=now, nullable=False)
    members = db.relationship("User", secondary="membership", back_populates="courses")


class Post(db.Model):
    """In a course, posts stay. With no course, they are Ephemeral and expire."""
    id = db.Column(db.Integer, primary_key=True)
    course_id = db.Column(db.ForeignKey("course.id", ondelete="CASCADE"), index=True)
    user_id = db.Column(db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False)
    kind = db.Column(db.String(20), default="other", nullable=False)
    text = db.Column(db.Text, nullable=False)
    file_key = db.Column(db.String(80), unique=True)
    file_name = db.Column(db.String(200))
    created_at = db.Column(db.DateTime, default=now, nullable=False)
    expires_at = db.Column(db.DateTime, index=True)

    user = db.relationship("User")
    course = db.relationship("Course")
    comments = db.relationship("Comment", passive_deletes=True, order_by="Comment.created_at",
                               back_populates="post")
    votes = db.relationship("Vote", passive_deletes=True)

    @property
    def expired(self):
        return self.expires_at is not None and self.expires_at <= now()

    @property
    def minutes_left(self):
        return max(0, int((self.expires_at - now()).total_seconds() // 60))

    @property
    def percent_left(self):
        return round(100 * (self.expires_at - now()) / EPHEMERAL_LIFETIME)

    @property
    def comment_count(self):
        return sum(not c.deleted for c in self.comments)

    def vote_of(self, user):
        return next((v.value for v in self.votes if v.user_id == user.id), 0)


class Vote(db.Model):
    user_id = db.Column(db.ForeignKey("user.id", ondelete="CASCADE"), primary_key=True)
    post_id = db.Column(db.ForeignKey("post.id", ondelete="CASCADE"), primary_key=True)
    value = db.Column(db.Integer, nullable=False)


Post.score = db.column_property(
    select(func.coalesce(func.sum(Vote.value), 0))
    .where(Vote.post_id == Post.id).correlate_except(Vote).scalar_subquery())


class Comment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    post_id = db.Column(db.ForeignKey("post.id", ondelete="CASCADE"), nullable=False, index=True)
    parent_id = db.Column(db.ForeignKey("comment.id", ondelete="CASCADE"))
    user_id = db.Column(db.ForeignKey("user.id", ondelete="SET NULL"))
    text = db.Column(db.Text, nullable=False)
    deleted = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=now, nullable=False)
    user = db.relationship("User")
    post = db.relationship("Post", back_populates="comments")


class Report(db.Model):
    """A report about exactly one thing: a post, a comment or a person."""
    id = db.Column(db.Integer, primary_key=True)
    reporter_id = db.Column(db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False)
    post_id = db.Column(db.ForeignKey("post.id", ondelete="CASCADE"), index=True)
    comment_id = db.Column(db.ForeignKey("comment.id", ondelete="CASCADE"), index=True)
    person_id = db.Column(db.ForeignKey("user.id", ondelete="CASCADE"), index=True)
    reason = db.Column(db.String(300), nullable=False)
    created_at = db.Column(db.DateTime, default=now, nullable=False)
    reporter = db.relationship("User", foreign_keys=[reporter_id])
    person = db.relationship("User", foreign_keys=[person_id])
    post = db.relationship("Post")
    comment = db.relationship("Comment")


def _user_fk(**kw):
    return db.Column(db.ForeignKey("user.id", ondelete="CASCADE"), **kw)


class Follow(db.Model):
    follower_id = _user_fk(primary_key=True)
    followed_id = _user_fk(primary_key=True)


class Block(db.Model):
    blocker_id = _user_fk(primary_key=True)
    blocked_id = _user_fk(primary_key=True)


class Message(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    sender_id = _user_fk(nullable=False, index=True)
    receiver_id = _user_fk(nullable=False, index=True)
    text = db.Column(db.Text, nullable=False)
    read = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=now, nullable=False)


class PartnerCard(db.Model):
    """"Looking for a study partner in this course"."""
    user_id = _user_fk(primary_key=True)
    course_id = db.Column(db.ForeignKey("course.id", ondelete="CASCADE"), primary_key=True)
    good_at = db.Column(db.String(200), nullable=False)
    needs = db.Column(db.String(200), nullable=False)
    free = db.Column(db.String(200), nullable=False)
    created_at = db.Column(db.DateTime, default=now, nullable=False)
    user = db.relationship("User")


class PartnerAnswer(db.Model):
    """Yes or pass on someone's card. Two yeses are a match."""
    user_id = _user_fk(primary_key=True)
    other_id = _user_fk(primary_key=True)
    course_id = db.Column(db.ForeignKey("course.id", ondelete="CASCADE"), primary_key=True)
    yes = db.Column(db.Boolean, nullable=False)


class EmailCode(db.Model):
    user_id = _user_fk(primary_key=True)
    purpose = db.Column(db.String(10), primary_key=True)
    code_hash = db.Column(db.String(64), nullable=False)
    tries = db.Column(db.Integer, default=0, nullable=False)
    expires_at = db.Column(db.DateTime, nullable=False)


class Attempt(db.Model):
    """Recent actions, for rate limits. Kept for a day at most."""
    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(300), nullable=False, index=True)
    at = db.Column(db.DateTime, default=now, nullable=False, index=True)
