"""Sign-up, login, email codes and settings."""
import re

from flask import current_app, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user, logout_user
from sqlalchemy.exc import IntegrityError

from . import db
from .i18n import t
from .models import User
from .routes import bp, field
from .services import (check_code, delete_user, record, remove_files, save_avatar, send_code,
                       too_many)


def by_email(email):
    return db.session.scalar(db.select(User).filter_by(email=email))


def by_username(name):
    return db.session.scalar(db.select(User).where(
        db.func.lower(User.username) == name.lower()))


def signup_error(username, email, password):
    domains = current_app.config["ALLOWED_EMAIL_DOMAINS"]
    if not re.fullmatch(r"[A-Za-z0-9_]{3,30}", username):
        return "err_username"
    if len(email) > 200 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        return "err_email"
    if domains and email.rsplit("@", 1)[1] not in domains:
        return "err_domain"
    if len(password) < 8:
        return "err_password"
    # High limit, because a whole campus can share one address.
    if too_many(f"signup:{request.remote_addr}", 100, 60):
        return "err_slow"
    same_email = by_email(email)
    if same_email and not same_email.verified:
        delete_user(same_email)  # nobody proved they own it, so it can't block the owner
        same_email = None
    if same_email or by_username(username):
        return "err_taken"
    return None


@bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("main.home"))
    if request.method == "POST":
        username, email = field("username"), field("email").lower()
        password = request.form.get("password", "")
        error = signup_error(username, email, password)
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
                record(f"signup:{request.remote_addr}")
                login_user(user)
                send_code(user, "verify")
                return redirect(url_for("main.verify"))
        flash(t(error))
    return render_template("auth.html", mode="register")


@bp.route("/verify", methods=["GET", "POST"])
@login_required
def verify():
    if current_user.verified:
        return redirect(url_for("main.home"))
    if request.method == "POST":
        if check_code(current_user, "verify", field("code")):
            current_user.verified = True
            db.session.commit()
            return redirect(url_for("main.home"))
        flash(t("err_code"))
    return render_template("verify.html")


@bp.post("/verify/resend")
@login_required
def resend():
    if not current_user.verified and not send_code(current_user, "verify"):
        flash(t("err_slow"))
    return redirect(url_for("main.verify"))


@bp.post("/verify/start-over")
@login_required
def start_over():
    if current_user.verified:
        return redirect(url_for("main.home"))
    user = current_user._get_current_object()
    logout_user()
    delete_user(user)
    return redirect(url_for("main.register"))


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("main.home"))
    if request.method == "POST":
        name, ip = field("username").lower()[:200], request.remote_addr
        pair = f"login:{name}:{ip}"
        if too_many(pair, 8, 15) or too_many(f"login:{ip}", 200, 15):
            flash(t("err_slow"))
        else:
            user = by_username(name)
            if user and user.check_password(request.form.get("password", "")):
                if user.banned:
                    flash(t("banned"))
                else:
                    login_user(user)
                    return redirect(url_for("main.home"))
            else:
                record(pair)
                record(f"login:{ip}")
                flash(t("err_login"))
    return render_template("auth.html", mode="login")


@bp.post("/logout")
def logout():
    logout_user()
    return redirect(url_for("main.login"))


@bp.route("/forgot", methods=["GET", "POST"])
def forgot():
    if request.method == "POST":
        email = field("email").lower()
        user = by_email(email)
        if user and user.verified:
            send_code(user, "reset")
        session["reset_email"] = email[:200]
        flash(t("reset_sent"))  # same answer either way
        return redirect(url_for("main.reset"))
    return render_template("forgot.html")


@bp.route("/reset", methods=["GET", "POST"])
def reset():
    email = session.get("reset_email")
    if not email:
        return redirect(url_for("main.forgot"))
    if request.method == "POST":
        password, user = request.form.get("password", ""), by_email(email)
        if len(password) < 8:
            flash(t("err_password"))
        elif user and check_code(user, "reset", field("code")):
            user.set_password(password)
            db.session.commit()
            session.pop("reset_email")
            flash(t("reset_done"))
            return redirect(url_for("main.login"))
        else:
            flash(t("err_code"))
    return render_template("reset.html")


@bp.route("/settings", methods=["GET", "POST"])
@login_required
def settings():
    if request.method == "POST":
        current_user.bio = field("bio")[:300]
        photo, old, message = request.files.get("photo"), None, "saved"
        if photo and photo.filename:
            key = save_avatar(photo)
            if key:
                old, current_user.avatar_key = current_user.avatar_key, key
            else:
                message = "err_photo"
        db.session.commit()
        remove_files([old])
        flash(t(message))
        return redirect(url_for("main.settings"))
    return render_template("settings.html")


def password_ok():
    """Ask for the password again before a sensitive change, with a limit on guesses."""
    key = f"confirm:{current_user.id}"
    if too_many(key, 8, 15):
        flash(t("err_slow"))
        return False
    if current_user.check_password(request.form.get("current", "")):
        return True
    record(key)
    flash(t("err_login"))
    return False


@bp.post("/settings/password")
@login_required
def change_password():
    if password_ok():
        if len(request.form.get("password", "")) < 8:
            flash(t("err_password"))
        else:
            current_user.set_password(request.form["password"])
            db.session.commit()
            login_user(current_user._get_current_object())
            flash(t("saved"))
    return redirect(url_for("main.settings"))


@bp.post("/settings/delete")
@login_required
def delete_account():
    if not password_ok():
        return redirect(url_for("main.settings"))
    user = current_user._get_current_object()
    logout_user()
    delete_user(user)
    return redirect(url_for("main.login"))
