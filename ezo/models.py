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
    user_id = db.Column(db.ForeignKey("user.id"), primary_key=True)
    course_id = db.Column(db.ForeignKey("course.id"), primary_key=True)
    joined_at = db.Column(db.DateTime, default=now, nullable=False)


class User(db.Model, UserMixin):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(30), unique=True, nullable=False)
    email = db.Column(db.String(200), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    is_moderator = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=now, nullable=False)
    courses = db.relationship("Course", secondary="membership",
                              back_populates="members", order_by="Course.name")

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


class Course(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), unique=True, nullable=False)
    faculty = db.Column(db.String(80), nullable=False)
    created_at = db.Column(db.DateTime, default=now, nullable=False)
    members = db.relationship("User", secondary="membership", back_populates="courses")


class Post(db.Model):
    """In a course, posts stay. With no course, they are Ephemeral and expire."""
    id = db.Column(db.Integer, primary_key=True)
    course_id = db.Column(db.ForeignKey("course.id"), index=True)
    user_id = db.Column(db.ForeignKey("user.id"), nullable=False)
    kind = db.Column(db.String(20), default="other", nullable=False)
    text = db.Column(db.Text, nullable=False)
    file_key = db.Column(db.String(80), unique=True)
    file_name = db.Column(db.String(200))
    created_at = db.Column(db.DateTime, default=now, nullable=False)
    expires_at = db.Column(db.DateTime, index=True)

    user = db.relationship("User")
    course = db.relationship("Course")
    comments = db.relationship("Comment", cascade="all, delete-orphan",
                               order_by="Comment.created_at", back_populates="post")
    votes = db.relationship("Vote", cascade="all, delete-orphan")
    reports = db.relationship("Report", cascade="all, delete-orphan", back_populates="post")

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
    user_id = db.Column(db.ForeignKey("user.id"), primary_key=True)
    post_id = db.Column(db.ForeignKey("post.id"), primary_key=True)
    value = db.Column(db.Integer, nullable=False)


Post.score = db.column_property(
    select(func.coalesce(func.sum(Vote.value), 0))
    .where(Vote.post_id == Post.id).correlate_except(Vote).scalar_subquery())


class Comment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    post_id = db.Column(db.ForeignKey("post.id"), nullable=False, index=True)
    parent_id = db.Column(db.ForeignKey("comment.id"))
    user_id = db.Column(db.ForeignKey("user.id"), nullable=False)
    text = db.Column(db.Text, nullable=False)
    deleted = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=now, nullable=False)
    user = db.relationship("User")
    post = db.relationship("Post", back_populates="comments")


class Report(db.Model):
    user_id = db.Column(db.ForeignKey("user.id"), primary_key=True)
    post_id = db.Column(db.ForeignKey("post.id"), primary_key=True)
    reason = db.Column(db.String(300), nullable=False)
    created_at = db.Column(db.DateTime, default=now, nullable=False)
    user = db.relationship("User")
    post = db.relationship("Post", back_populates="reports")
