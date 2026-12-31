import os
import re
import secrets
import sqlite3
import time

from flask import Flask, render_template
from flask_login import LoginManager
from flask_migrate import Migrate
from flask_sqlalchemy import SQLAlchemy
from flask_wtf.csrf import CSRFError, CSRFProtect
from sqlalchemy import MetaData, event
from sqlalchemy.engine import Engine
from werkzeug.middleware.proxy_fix import ProxyFix

db = SQLAlchemy(metadata=MetaData(naming_convention={
    "ix": "ix_%(column_0_label)s", "uq": "uq_%(table_name)s_%(column_0_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s", "pk": "pk_%(table_name)s"}))
migrate = Migrate()
login_manager = LoginManager()
login_manager.login_view = "main.login"
login_manager.login_message = None
csrf = CSRFProtect()


@event.listens_for(Engine, "connect")
def _sqlite_foreign_keys(connection, _):
    """SQLite ignores ON DELETE CASCADE unless asked; Postgres always honours it."""
    if isinstance(connection, sqlite3.Connection):
        connection.execute("PRAGMA foreign_keys=ON")


def _database_url():
    url = os.environ.get("DATABASE_URL") or "sqlite:///ezo.db"
    return re.sub(r"^postgres(ql)?://", "postgresql+psycopg://", url)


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
        SQLALCHEMY_DATABASE_URI=_database_url(),
        UPLOAD_DIR=os.path.join(app.instance_path, "uploads"),
        MAX_CONTENT_LENGTH=20 * 1024 * 1024,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("HTTPS_ONLY") == "1",
        ALLOWED_EMAIL_DOMAINS=[d.strip().lower() for d in domains.split(",") if d.strip()],
        SMTP_HOST=os.environ.get("SMTP_HOST"),
        SMTP_PORT=int(os.environ.get("SMTP_PORT", "587")),
        SMTP_USER=os.environ.get("SMTP_USER"),
        SMTP_PASSWORD=os.environ.get("SMTP_PASSWORD"),
        MAIL_FROM=os.environ.get("MAIL_FROM") or os.environ.get("SMTP_USER"),
    )
    if config:
        app.config.update(config)
    if not app.config.get("SECRET_KEY"):
        app.config["SECRET_KEY"] = _secret_key(app)
    os.makedirs(app.config["UPLOAD_DIR"], exist_ok=True)

    if os.environ.get("BEHIND_PROXY") == "1":
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    db.init_app(app)
    migrate.init_app(app, db, render_as_batch=True)
    login_manager.init_app(app)
    csrf.init_app(app)

    from . import account, cli, i18n, models, people, routes, services  # noqa: F401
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

    last_purge = [float("-inf")]

    @app.before_request
    def tidy():
        """Clean up expired data every few minutes while the site is in use."""
        if not app.testing and time.monotonic() - last_purge[0] > 300:
            last_purge[0] = time.monotonic()
            services.purge_expired()

    @app.after_request
    def headers(response):
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self' 'unsafe-inline'; object-src 'none'; "
            "base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        return response

    return app
