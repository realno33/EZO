from flask import (Blueprint, abort, current_app, flash, redirect, render_template,
                   request, send_from_directory, session, url_for)
from flask_login import current_user, login_required
from sqlalchemy import or_

from . import db
from .i18n import RULES, lang, t
from .models import (EPHEMERAL_LIFETIME, KINDS, Comment, Course, Follow, PartnerAnswer,
                     PartnerCard, Post, Report, User, Vote, now)
from .services import (ALLOWED, delete_posts, extension, purge_expired, record, save_upload,
                       too_many)

bp = Blueprint("main", __name__)


PER_PAGE = 30
BEFORE_VERIFY = {"main.verify", "main.resend", "main.start_over", "main.logout",
                 "main.set_lang", "main.rules"}


@bp.before_request
def need_verified():
    if (current_user.is_authenticated and not current_user.verified
            and request.endpoint not in BEFORE_VERIFY):
        return redirect(url_for("main.verify"))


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
    """Check length and slow down anyone flooding the site."""
    key = f"write:{current_user.id}"
    if not text or len(text) > 5000:
        flash(t("err_text"))
    elif too_many(key, 30, 5):
        flash(t("err_slow"))
    else:
        record(key)
        return True
    return False


def paginate(query):
    page = max(1, request.args.get("page", 1, type=int))
    rows = db.session.scalars(query.limit(PER_PAGE + 1).offset((page - 1) * PER_PAGE)).all()
    return rows[:PER_PAGE], page, len(rows) > PER_PAGE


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
    posts, page, more = paginate(query.order_by(Post.created_at.desc(), Post.id.desc()))
    return render_template("course.html", course=course, posts=posts, kind=kind,
                           sort=sort, q=q, page=page, more=more, joined=course in current_user.courses)


@bp.post("/course/<int:course_id>/membership")
@login_required
def membership(course_id):
    course = db.get_or_404(Course, course_id)
    if course in current_user.courses:
        current_user.courses.remove(course)
        db.session.execute(db.delete(PartnerCard).filter_by(
            user_id=current_user.id, course_id=course.id))
        db.session.execute(db.delete(PartnerAnswer).where(
            PartnerAnswer.course_id == course.id,
            or_(PartnerAnswer.user_id == current_user.id,
                PartnerAnswer.other_id == current_user.id)))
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
    query = db.select(Post).where(Post.expires_at > now())
    following = request.args.get("show") == "following"
    if following:
        query = query.where(Post.user_id.in_(
            db.select(Follow.followed_id).filter_by(follower_id=current_user.id)))
    posts, page, more = paginate(query.order_by(Post.created_at.desc(), Post.id.desc()))
    return render_template("ephemeral.html", posts=posts, following=following,
                           page=page, more=more)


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
    delete_posts(Post.id == post.id)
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
    db.session.execute(db.delete(Report).filter_by(comment_id=comment.id))
    db.session.commit()
    return redirect(url_for("main.post", post_id=comment.post_id))


# --- reports and moderation ---

@bp.post("/report/<any(post,comment,person):kind>/<int:item_id>")
@login_required
def report(kind, item_id):
    db.get_or_404({"post": Post, "comment": Comment, "person": User}[kind], item_id)
    about = {f"{kind}_id": item_id, "reporter_id": current_user.id}
    exists = db.session.scalar(db.select(Report.id).filter_by(**about))
    if field("reason") and not exists:
        db.session.add(Report(reason=field("reason")[:300], **about))
        db.session.commit()
    flash(t("reported"))
    if kind == "post":
        return redirect(url_for("main.post", post_id=item_id))
    if kind == "comment":
        return redirect(url_for("main.post",
                                post_id=db.session.get(Comment, item_id).post_id))
    return redirect(url_for("main.profile", username=db.session.get(User, item_id).username))


def require_moderator():
    if not current_user.is_moderator:
        abort(403)


@bp.route("/moderation", methods=["GET", "POST"])
@login_required
def moderation():
    require_moderator()
    if request.method == "POST":
        db.session.execute(db.delete(Report).filter_by(
            id=request.form.get("report_id", type=int)))
        db.session.commit()
        return redirect(url_for("main.moderation"))
    purge_expired()
    reports = db.session.scalars(db.select(Report).order_by(Report.created_at)).all()
    return render_template("moderation.html", reports=reports)


@bp.post("/course/<int:course_id>/delete")
@login_required
def delete_course(course_id):
    require_moderator()
    db.get_or_404(Course, course_id)
    delete_posts(Post.course_id == course_id)
    db.session.execute(db.delete(Course).where(Course.id == course_id))
    db.session.commit()
    return redirect(url_for("main.home"))


@bp.get("/rules")
def rules():
    return render_template("rules.html", rules=RULES[0 if lang() == "ka" else 1])
