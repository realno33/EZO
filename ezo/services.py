import os
import uuid

from flask import current_app
from werkzeug.utils import secure_filename

from . import db
from .models import Post, now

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


def delete_posts(posts):
    keys = [p.file_key for p in posts if p.file_key]
    for post in posts:
        db.session.delete(post)
    db.session.commit()
    for key in keys:
        try:
            os.remove(os.path.join(current_app.config["UPLOAD_DIR"], key))
        except FileNotFoundError:
            pass


def purge_expired():
    """Really delete expired posts, with their comments, votes and files."""
    expired = db.session.scalars(db.select(Post).where(Post.expires_at <= now())).all()
    if expired:
        delete_posts(expired)
    return len(expired)
