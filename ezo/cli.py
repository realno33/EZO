import click

from . import db
from .models import Course, User
from .services import purge_expired

STARTERS = ["Data Structures", "Discrete Mathematics", "Operating Systems"]


def init_app(app):
    @app.cli.command("purge")
    def purge():
        """Delete expired Ephemeral posts. Run this from cron."""
        click.echo(f"Deleted {purge_expired()} expired posts")

    @app.cli.command("seed")
    def seed():
        """Add a few starter courses."""
        for name in STARTERS:
            if not db.session.scalar(db.select(Course).filter_by(name=name)):
                db.session.add(Course(name=name, faculty="Computer Science"))
        db.session.commit()
        click.echo("Starter courses are ready")

    @app.cli.command("make-moderator")
    @click.argument("username")
    def make_moderator(username):
        """Give an existing user moderator rights."""
        user = db.session.scalar(db.select(User).filter_by(username=username))
        if not user:
            raise click.ClickException("No such user")
        user.is_moderator = True
        db.session.commit()
        click.echo(f"{username} is now a moderator")
