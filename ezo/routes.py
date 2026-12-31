import re

from flask import (Blueprint, abort, current_app, flash, redirect, render_template,
                   request, send_from_directory, session, url_for)
from flask_login import current_user, login_required, login_user, logout_user
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError

from . import db
from .i18n import t
from .models import (EPHEMERAL_LIFETIME, KINDS, Comment, Course, Post, Report, User,
                     Vote, now)
from .services import ALLOWED, delete_posts, extension, purge_expired, save_upload

bp = Blueprint("main", __name__)


def field(name):
    return request.form.get(name, "").strip()


def get_post(post_id):
    post = db.get_or_404(Post, post_id)
    if post.expired:
        purge_expired()
        abort(404)
    return post


def require_member(course):
    """Ephemeral is open to everyone; courses need you to join first."""
    if course is not None and course not in current_user.courses:
        abort(403)


def valid_text(text):
    if text and len(text) <= 5000:
        return True
    flash(t("err_text"))
    return False


def create_post(course):
    text, file = field("text"), request.files.get("file")
    if not valid_text(text):
        return False
    post = Post(user_id=current_user.id, text=text)
    if file and file.filename:
        if extension(file.filename) not in ALLOWED:
            flash(t("err_file"))
            return False
        post.file_key, post.file_name = save_upload(file)
    if course:
        post.course_id = course.id
        post.kind = field("kind") if field("kind") in KINDS else "other"
    else:
        post.created_at = now()
        post.expires_at = post.created_at + EPHEMERAL_LIFETIME
    db.session.add(post)
    db.session.commit()
    return True


# --- accounts ---

@bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("main.home"))
    if request.method == "POST":
        username, email = field("username"), field("email").lower()
        password = request.form.get("password", "")
        domains = current_app.config["ALLOWED_EMAIL_DOMAINS"]
        error = None
        if not re.fullmatch(r"[A-Za-z0-9_]{3,30}", username):
            error = "err_username"
        elif len(email) > 200 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            error = "err_email"
        elif domains and email.rsplit("@", 1)[1] not in domains:
            error = "err_domain"
        elif len(password) < 8:
            error = "err_password"
        elif db.session.scalar(db.select(User).where(or_(
                db.func.lower(User.username) == username.lower(), User.email == email))):
            error = "err_taken"
        if not error:
            user = User(username=username, email=email)
            user.set_password(password)
            db.session.add(user)
            try:
                db.session.commit()
            except IntegrityError:
                db.session.rollback()
                error = "err_taken"
            else:
                login_user(user)
                return redirect(url_for("main.home"))
        flash(t(error))
    return render_template("auth.html", mode="register")


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("main.home"))
    if request.method == "POST":
        user = db.session.scalar(db.select(User).where(
            db.func.lower(User.username) == field("username").lower()))
        if user and user.check_password(request.form.get("password", "")):
            login_user(user)
            return redirect(url_for("main.home"))
        flash(t("err_login"))
    return render_template("auth.html", mode="login")


@bp.post("/logout")
def logout():
    logout_user()
    return redirect(url_for("main.login"))


@bp.post("/lang/<code>")
def set_lang(code):
    if code in ("ka", "en"):
        session["lang"] = code
    path = field("path")
    # Only ever go back to a page on this site.
    safe = path.startswith("/") and not path.startswith("//") and "\\" not in path
    return redirect(path if safe else url_for("main.home"))


# --- courses ---

@bp.route("/", methods=["GET", "POST"])
@login_required
def home():
    if request.method == "POST":
        name, faculty = field("name"), field("faculty")
        if not (0 < len(name) <= 80 and 0 < len(faculty) <= 80):
            flash(t("err_course"))
            return redirect(url_for("main.home"))
        course = db.session.scalar(db.select(Course).where(
            db.func.lower(Course.name) == name.lower()))
        if not course:
            course = Course(name=name, faculty=faculty)
            db.session.add(course)
        if course not in current_user.courses:
            current_user.courses.append(course)
        db.session.commit()
        return redirect(url_for("main.course", course_id=course.id))
    q = request.args.get("q", "").strip()
    query = db.select(Course).order_by(Course.name)
    if q:
        query = query.where(or_(Course.name.icontains(q, autoescape=True),
                                Course.faculty.icontains(q, autoescape=True)))
    courses = [c for c in db.session.scalars(query) if q or c not in current_user.courses]
    return render_template("home.html", courses=courses, q=q)


@bp.route("/course/<int:course_id>", methods=["GET", "POST"])
@login_required
def course(course_id):
    course = db.get_or_404(Course, course_id)
    if request.method == "POST":
        require_member(course)
        create_post(course)
        return redirect(url_for("main.course", course_id=course.id))
    kind, sort = request.args.get("kind", ""), request.args.get("sort", "new")
    q = request.args.get("q", "").strip()
    query = db.select(Post).filter_by(course_id=course.id)
    if kind in KINDS:
        query = query.where(Post.kind == kind)
    if q:
        query = query.where(or_(Post.text.icontains(q, autoescape=True),
                                Post.file_name.icontains(q, autoescape=True)))
    if sort == "top":
        query = query.order_by(Post.score.desc())
    posts = db.session.scalars(query.order_by(Post.created_at.desc()).limit(100)).all()
    return render_template("course.html", course=course, posts=posts, kind=kind,
                           sort=sort, q=q, joined=course in current_user.courses)


@bp.post("/course/<int:course_id>/membership")
@login_required
def membership(course_id):
    course = db.get_or_404(Course, course_id)
    if course in current_user.courses:
        current_user.courses.remove(course)
    else:
        current_user.courses.append(course)
    db.session.commit()
    return redirect(url_for("main.course", course_id=course.id))


@bp.route("/ephemeral", methods=["GET", "POST"])
@login_required
def ephemeral():
    if request.method == "POST":
        create_post(None)
        return redirect(url_for("main.ephemeral"))
    purge_expired()
    posts = db.session.scalars(db.select(Post).where(Post.expires_at > now())
                               .order_by(Post.created_at.desc()).limit(100)).all()
    return render_template("ephemeral.html", posts=posts)


# --- posts ---

@bp.route("/post/<int:post_id>", methods=["GET", "POST"])
@login_required
def post(post_id):
    post = get_post(post_id)
    if request.method == "POST":
        require_member(post.course)
        parent_id = request.form.get("parent_id", type=int)
        if parent_id and parent_id not in [c.id for c in post.comments]:
            abort(404)
        if valid_text(field("text")):
            db.session.add(Comment(post_id=post.id, parent_id=parent_id,
                                   user_id=current_user.id, text=field("text")))
            db.session.commit()
        return redirect(url_for("main.post", post_id=post.id))
    children = {}
    for c in post.comments:
        children.setdefault(c.parent_id, []).append(c)
    can_write = post.course is None or post.course in current_user.courses
    return render_template("post.html", post=post, children=children, can_write=can_write)


@bp.post("/post/<int:post_id>/vote")
@login_required
def vote(post_id):
    post = get_post(post_id)
    require_member(post.course)
    value = request.form.get("value", type=int)
    if value not in (1, -1):
        abort(400)
    existing = db.session.get(Vote, (current_user.id, post.id))
    if existing and existing.value == value:
        db.session.delete(existing)  # same button again takes the vote back
    elif existing:
        existing.value = value
    else:
        db.session.add(Vote(user_id=current_user.id, post_id=post.id, value=value))
    db.session.commit()
    if field("from") == "post":
        return redirect(url_for("main.post", post_id=post.id))
    if post.course_id:
        return redirect(url_for("main.course", course_id=post.course_id) + f"#p{post.id}")
    return redirect(url_for("main.ephemeral") + f"#p{post.id}")


@bp.get("/post/<int:post_id>/file")
@login_required
def download(post_id):
    post = get_post(post_id)
    if not post.file_key:
        abort(404)
    # Always a download, never rendered on our own domain.
    return send_from_directory(current_app.config["UPLOAD_DIR"], post.file_key,
                               as_attachment=True, download_name=post.file_name)


@bp.post("/post/<int:post_id>/delete")
@login_required
def delete_post(post_id):
    post = get_post(post_id)
    if post.user_id != current_user.id and not current_user.is_moderator:
        abort(403)
    course_id = post.course_id
    delete_posts([post])
    if course_id:
        return redirect(url_for("main.course", course_id=course_id))
    return redirect(url_for("main.ephemeral"))


@bp.post("/comment/<int:comment_id>/delete")
@login_required
def delete_comment(comment_id):
    comment = db.get_or_404(Comment, comment_id)
    if comment.user_id != current_user.id and not current_user.is_moderator:
        abort(403)
    comment.deleted, comment.text = True, ""  # keep the row so replies stay in place
    db.session.commit()
    return redirect(url_for("main.post", post_id=comment.post_id))


@bp.post("/post/<int:post_id>/report")
@login_required
def report(post_id):
    post = get_post(post_id)
    if field("reason") and not db.session.get(Report, (current_user.id, post.id)):
        db.session.add(Report(user_id=current_user.id, post_id=post.id,
                              reason=field("reason")[:300]))
        db.session.commit()
    flash(t("reported"))
    return redirect(url_for("main.post", post_id=post.id))


@bp.route("/moderation", methods=["GET", "POST"])
@login_required
def moderation():
    if not current_user.is_moderator:
        abort(403)
    if request.method == "POST":  # keep the post, close its reports
        db.session.execute(db.delete(Report).filter_by(
            post_id=request.form.get("post_id", type=int)))
        db.session.commit()
        return redirect(url_for("main.moderation"))
    purge_expired()
    posts = db.session.scalars(db.select(Post).where(Post.reports.any())).all()
    return render_template("moderation.html", posts=posts)
