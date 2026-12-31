"""Profiles, following, blocking, messages, replies and study partners."""
from flask import (abort, current_app, flash, redirect, render_template, request,
                   send_from_directory, url_for)
from flask_login import current_user, login_required
from sqlalchemy import and_, or_
from sqlalchemy.orm import aliased

from . import db
from .account import by_username
from .i18n import t
from .models import (Block, Comment, Course, Follow, Message, PartnerAnswer, PartnerCard,
                     Post, User, now)
from .routes import bp, field, require_member, require_moderator, valid_text


def person(username):
    user = by_username(username)
    if not user or not user.verified:
        abort(404)
    return user


def toggle(model, **key):
    row = db.session.scalar(db.select(model).filter_by(**key))
    if row:
        db.session.delete(row)
    else:
        db.session.add(model(**key))
    db.session.commit()
    return not row


def blocked(a, b):
    return db.session.scalar(db.select(Block.blocker_id).where(or_(
        and_(Block.blocker_id == a, Block.blocked_id == b),
        and_(Block.blocker_id == b, Block.blocked_id == a)))) is not None


def blocked_ids():
    """Everyone I blocked or who blocked me."""
    me = current_user.id
    return db.union(db.select(Block.blocked_id).where(Block.blocker_id == me),
                    db.select(Block.blocker_id).where(Block.blocked_id == me))


# --- profiles ---

@bp.get("/u/<username>")
@login_required
def profile(username):
    user = person(username)
    posts = db.session.scalars(db.select(Post).where(
        Post.user_id == user.id, or_(Post.expires_at.is_(None), Post.expires_at > now()))
        .order_by(Post.created_at.desc()).limit(20)).all()
    return render_template(
        "profile.html", user=user, posts=posts,
        follows=db.session.get(Follow, (current_user.id, user.id)),
        i_block=db.session.get(Block, (current_user.id, user.id)))


@bp.get("/u/<username>/photo")
@login_required
def photo(username):
    user = person(username)
    if not user.avatar_key:
        abort(404)
    return send_from_directory(current_app.config["UPLOAD_DIR"], user.avatar_key,
                               mimetype="image/jpeg")


@bp.post("/u/<username>/<any(follow,block,ban):action>")
@login_required
def person_action(username, action):
    user = person(username)
    if user.id == current_user.id:
        abort(400)
    if action == "follow":
        if db.session.get(Follow, (current_user.id, user.id)) or not blocked(current_user.id, user.id):
            toggle(Follow, follower_id=current_user.id, followed_id=user.id)
    elif action == "block":
        if toggle(Block, blocker_id=current_user.id, blocked_id=user.id):
            db.session.execute(db.delete(Follow).where(or_(
                and_(Follow.follower_id == current_user.id, Follow.followed_id == user.id),
                and_(Follow.follower_id == user.id, Follow.followed_id == current_user.id))))
            db.session.commit()
    else:
        require_moderator()
        if user.is_moderator:
            abort(403)
        user.banned = not user.banned
        db.session.commit()
    return redirect(url_for("main.profile", username=user.username))


# --- messages ---

def unread():
    return db.session.scalar(db.select(db.func.count(Message.id)).where(
        Message.receiver_id == current_user.id, Message.read.is_(False),
        Message.sender_id.not_in(blocked_ids())))


@bp.get("/messages")
@login_required
def messages():
    me = current_user.id
    other = db.case((Message.sender_id == me, Message.receiver_id), else_=Message.sender_id)
    latest = db.select(db.func.max(Message.id)).where(
        or_(Message.sender_id == me, Message.receiver_id == me)).group_by(other)
    chats = db.session.execute(db.select(Message, User).join(User, User.id == other)
                               .where(Message.id.in_(latest)).order_by(Message.id.desc())).all()
    return render_template("messages.html", chats=chats)


@bp.route("/messages/<username>", methods=["GET", "POST"])
@login_required
def chat(username):
    user, me = person(username), current_user.id
    if user.id == me:
        return redirect(url_for("main.messages"))
    closed = blocked(me, user.id) or user.banned
    if request.method == "POST":
        if closed:
            abort(403)
        if valid_text(field("text")):
            db.session.add(Message(sender_id=me, receiver_id=user.id, text=field("text")))
            db.session.commit()
        return redirect(url_for("main.chat", username=user.username) + "#end")
    after = request.args.get("after", type=int)
    query = db.select(Message).where(or_(
        and_(Message.sender_id == me, Message.receiver_id == user.id),
        and_(Message.sender_id == user.id, Message.receiver_id == me)))
    if after is not None:
        query = query.where(Message.id > after)
    rows = db.session.scalars(query.order_by(Message.id.desc()).limit(200)).all()[::-1]
    db.session.execute(db.update(Message).where(
        Message.id.in_([m.id for m in rows if m.receiver_id == me])).values(read=True))
    db.session.commit()
    template = "chat.html" if after is None else "_messages.html"
    return render_template(template, user=user, rows=rows, closed=closed)


# --- replies ---

def replies_query():
    parent, me = aliased(Comment), current_user.id
    return (db.select(Comment).join(Post, Post.id == Comment.post_id)
            .outerjoin(parent, parent.id == Comment.parent_id)
            .where(Comment.deleted.is_(False), Comment.user_id != me,
                   or_(Post.user_id == me, parent.user_id == me),
                   or_(Post.expires_at.is_(None), Post.expires_at > now())))


def new_replies():
    query = replies_query().where(Comment.created_at > current_user.seen_replies_at)
    return db.session.scalar(db.select(db.func.count()).select_from(query.subquery()))


@bp.get("/replies")
@login_required
def replies():
    rows = db.session.scalars(replies_query().order_by(Comment.created_at.desc()).limit(50)).all()
    seen = current_user.seen_replies_at
    current_user.seen_replies_at = now()
    db.session.commit()
    return render_template("replies.html", rows=rows, seen=seen)


# --- study partners ---

@bp.route("/course/<int:course_id>/partners", methods=["GET", "POST"])
@login_required
def partners(course_id):
    course, me = db.get_or_404(Course, course_id), current_user.id
    require_member(course)
    here = url_for("main.partners", course_id=course.id)
    card = db.session.get(PartnerCard, (me, course.id))
    if request.method == "POST":
        values = {k: field(k)[:200] for k in ("good_at", "needs", "free")}
        if not all(values.values()):
            flash(t("err_text"))
        else:
            if not card:
                card = PartnerCard(user_id=me, course_id=course.id)
                db.session.add(card)
            for key, value in values.items():
                setattr(card, key, value)
            db.session.commit()
        return redirect(here)
    mine, theirs = aliased(PartnerAnswer), aliased(PartnerAnswer)
    cards = (db.select(PartnerCard).join(User, User.id == PartnerCard.user_id)
             .outerjoin(mine, and_(mine.user_id == me, mine.course_id == course.id,
                                   mine.other_id == PartnerCard.user_id))
             .where(PartnerCard.course_id == course.id, PartnerCard.user_id != me,
                    User.banned.is_(False), User.id.not_in(blocked_ids())))
    nxt = card and db.session.scalar(cards.where(mine.user_id.is_(None))
                                     .order_by(PartnerCard.created_at).limit(1))
    matches = db.session.scalars(cards.join(theirs, and_(
        theirs.user_id == PartnerCard.user_id, theirs.other_id == me,
        theirs.course_id == course.id)).where(mine.yes, theirs.yes)).all() if card else []
    return render_template("partners.html", course=course, card=card, next=nxt, matches=matches)


@bp.post("/course/<int:course_id>/partners/answer")
@login_required
def partner_answer(course_id):
    course, me = db.get_or_404(Course, course_id), current_user.id
    require_member(course)
    other = request.form.get("user_id", type=int) or 0
    if (other == me or not db.session.get(PartnerCard, (me, course.id))
            or not db.session.get(PartnerCard, (other, course.id)) or blocked(me, other)):
        abort(404)
    yes = field("answer") == "yes"
    db.session.merge(PartnerAnswer(user_id=me, other_id=other, course_id=course.id, yes=yes))
    db.session.commit()
    back = db.session.get(PartnerAnswer, (other, me, course.id))
    if yes and back and back.yes:
        flash(t("matched"))
    return redirect(url_for("main.partners", course_id=course.id))


@bp.post("/course/<int:course_id>/partners/<any(again,stop):action>")
@login_required
def partner_reset(course_id, action):
    mine = {"user_id": current_user.id, "course_id": course_id}
    if action == "again":
        db.session.execute(db.delete(PartnerAnswer).filter_by(yes=False, **mine))
    else:
        db.session.execute(db.delete(PartnerCard).filter_by(**mine))
        db.session.execute(db.delete(PartnerAnswer).where(
            PartnerAnswer.course_id == course_id,
            or_(PartnerAnswer.user_id == current_user.id,
                PartnerAnswer.other_id == current_user.id)))
    db.session.commit()
    return redirect(url_for("main.partners", course_id=course_id))
