import os
import secrets

from flask import Flask, render_template
from flask_login import LoginManager
from flask_sqlalchemy import SQLAlchemy
from flask_wtf.csrf import CSRFError, CSRFProtect

db = SQLAlchemy()
login_manager = LoginManager()
login_manager.login_view = "main.login"
login_manager.login_message = None
csrf = CSRFProtect()


def _secret_key(app):
    """Use SECRET_KEY if set, otherwise a random key kept out of git."""
    if os.environ.get("SECRET_KEY"):
        return os.environ["SECRET_KEY"]
    path = os.path.join(app.instance_path, "secret_key")
    if not os.path.exists(path):
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(secrets.token_hex(32))
    with open(path) as f:
        return f.read()


def create_app(config=None):
    app = Flask(__name__, instance_relative_config=True)
    os.makedirs(app.instance_path, exist_ok=True)
    domains = os.environ.get("ALLOWED_EMAIL_DOMAINS", "")
    app.config.update(
        SQLALCHEMY_DATABASE_URI=os.environ.get("DATABASE_URL", "sqlite:///ezo.db"),
        UPLOAD_DIR=os.path.join(app.instance_path, "uploads"),
        MAX_CONTENT_LENGTH=20 * 1024 * 1024,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("HTTPS_ONLY") == "1",
        ALLOWED_EMAIL_DOMAINS=[d.strip().lower() for d in domains.split(",") if d.strip()],
    )
    if config:
        app.config.update(config)
    if not app.config.get("SECRET_KEY"):
        app.config["SECRET_KEY"] = _secret_key(app)
    os.makedirs(app.config["UPLOAD_DIR"], exist_ok=True)

    db.init_app(app)
    login_manager.init_app(app)
    csrf.init_app(app)

    from . import cli, i18n, models, routes
    app.register_blueprint(routes.bp)
    i18n.init_app(app)
    cli.init_app(app)

    def error_page(code, key):
        def handler(_):
            return render_template("error.html", code=code, key=key), code
        return handler

    app.register_error_handler(403, error_page(403, "err_403"))
    app.register_error_handler(404, error_page(404, "err_404"))
    app.register_error_handler(413, error_page(413, "err_413"))
    app.register_error_handler(CSRFError, error_page(400, "err_csrf"))

    with app.app_context():
        db.create_all()
    return app
