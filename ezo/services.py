import hashlib
import hmac
import os
import secrets
import smtplib
import ssl
import threading
import uuid
from datetime import timedelta
from email.message import EmailMessage

from flask import current_app
from PIL import Image, ImageOps
from werkzeug.utils import secure_filename

from . import db
from .models import Attempt, Comment, EmailCode, Post, User, now

ALLOWED = {"pdf", "docx", "pptx", "xlsx", "txt", "md", "png", "jpg", "jpeg", "zip",
           "py", "c", "cpp", "h", "java", "ipynb"}


def extension(name):
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""


def save_upload(file):
    """Store under a random name, so two uploads can never overwrite each other."""
    ext = extension(file.filename)
    key = f"{uuid.uuid4().hex}.{ext}"
    file.save(os.path.join(current_app.config["UPLOAD_DIR"], key))
    # secure_filename drops Georgian letters, so only strip path parts here.
    shown = file.filename.replace("\\", "/").rsplit("/", 1)[-1][-200:]
    return key, shown or secure_filename(key)


def save_avatar(file):
    """Re-encode to a small JPEG. Returns None if it isn't a usable image."""
    try:
        image = Image.open(file.stream, formats=["PNG", "JPEG", "WEBP"])
        if image.width * image.height > 40_000_000:
            return None
        image = ImageOps.fit(ImageOps.exif_transpose(image).convert("RGB"), (256, 256))
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return None
    key = f"{uuid.uuid4().hex}.jpg"
    image.save(os.path.join(current_app.config["UPLOAD_DIR"], key), "JPEG", quality=85)
    return key


def remove_files(keys):
    for key in keys:
        if key:
            try:
                os.remove(os.path.join(current_app.config["UPLOAD_DIR"], key))
            except FileNotFoundError:
                pass


def delete_posts(*where):
    """Delete matching posts. The database cascades to comments, votes and reports."""
    keys = db.session.scalars(db.select(Post.file_key).where(*where)).all()
    count = db.session.execute(db.delete(Post).where(*where)).rowcount
    db.session.commit()
    remove_files(keys)
    return count


def delete_user(user):
    """Everything goes, except that replies to their comments keep their place."""
    user_id, avatar = user.id, user.avatar_key
    db.session.execute(db.update(Comment).where(Comment.user_id == user_id)
                       .values(deleted=True, text=""))
    delete_posts(Post.user_id == user_id)
    db.session.execute(db.delete(User).where(User.id == user_id))
    db.session.commit()
    remove_files([avatar])


def purge_expired():
    """Really delete expired posts and files, old codes, attempts and dead sign-ups."""
    count = delete_posts(Post.expires_at <= now())
    day_ago = now() - timedelta(days=1)
    db.session.execute(db.delete(EmailCode).where(EmailCode.expires_at <= now()))
    db.session.execute(db.delete(Attempt).where(Attempt.at < day_ago))
    db.session.execute(db.delete(User).where(User.verified.is_(False),
                                             User.created_at < day_ago))
    db.session.commit()
    return count


# --- rate limits ---

def too_many(key, limit, minutes):
    since = now() - timedelta(minutes=minutes)
    return db.session.scalar(db.select(db.func.count(Attempt.id)).where(
        Attempt.key == key, Attempt.at > since)) >= limit


def record(key):
    db.session.add(Attempt(key=key))
    db.session.commit()


# --- email codes ---

def _hash(user, purpose, code):
    return hmac.new(current_app.config["SECRET_KEY"].encode(),
                    f"{user.id}:{purpose}:{code}".encode(), hashlib.sha256).hexdigest()


def _deliver(app, message):
    try:
        with smtplib.SMTP(app.config["SMTP_HOST"], app.config["SMTP_PORT"], timeout=20) as s:
            s.starttls(context=ssl.create_default_context())
            if app.config["SMTP_USER"]:
                s.login(app.config["SMTP_USER"], app.config["SMTP_PASSWORD"])
            s.send_message(message)
    except (OSError, smtplib.SMTPException):
        app.logger.exception("Could not send email")


def send_code(user, purpose):
    """Email a six-digit code. Returns False if too many were sent already."""
    if too_many(f"code:{user.id}", 5, 60):
        return False
    record(f"code:{user.id}")
    code = f"{secrets.randbelow(10**6):06d}"
    db.session.merge(EmailCode(user_id=user.id, purpose=purpose, tries=0,
                               code_hash=_hash(user, purpose, code),
                               expires_at=now() + timedelta(minutes=15)))
    db.session.commit()
    app = current_app._get_current_object()
    if app.testing:
        app.extensions.setdefault("outbox", []).append(code)
    elif not app.config["SMTP_HOST"]:
        app.logger.warning("No SMTP_HOST set, so no email sent. Code for %s: %s",
                           user.username, code)
    else:
        message = EmailMessage()
        message["Subject"] = "ეზო: შენი კოდი / your code"
        message["From"], message["To"] = app.config["MAIL_FROM"], user.email
        message.set_content(
            f"შენი კოდია {code}. მოქმედებს 15 წუთი.\n\n"
            f"Your Ezo code is {code}. It works for 15 minutes.\n"
            "If you didn't ask for it, ignore this email.\n")
        threading.Thread(target=_deliver, args=(app, message)).start()
    return True


def check_code(user, purpose, code):
    row = db.session.get(EmailCode, (user.id, purpose))
    if not row or row.expires_at <= now() or row.tries >= 5:
        return False
    if hmac.compare_digest(row.code_hash, _hash(user, purpose, code)):
        db.session.delete(row)
        db.session.commit()
        return True
    db.session.execute(db.update(EmailCode).filter_by(user_id=user.id, purpose=purpose)
                       .values(tries=EmailCode.tries + 1))
    db.session.commit()
    return False
