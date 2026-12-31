import io
import os
from datetime import timedelta

import pytest

from ezo import create_app, db
from ezo.models import Comment, Course, Post, User, now


@pytest.fixture
def app(tmp_path):
    return create_app({"TESTING": True, "WTF_CSRF_ENABLED": False, "SECRET_KEY": "test",
                       "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path}/t.db",
                       "UPLOAD_DIR": str(tmp_path / "up"), "ALLOWED_EMAIL_DOMAINS": []})


def signup(app, name):
    c = app.test_client()
    r = c.post("/register", data={"username": name, "email": f"{name}@x.ge", "password": "long-enough"})
    assert r.status_code == 302
    return c


def test_login_and_hashing(app):
    signup(app, "nino")
    with app.app_context():
        assert "long-enough" not in db.session.scalar(db.select(User)).password_hash
    c = app.test_client()
    assert c.get("/").status_code == 302
    assert c.post("/login", data={"username": "nino", "password": "bad"}).status_code == 200
    assert c.post("/login", data={"username": "Nino", "password": "long-enough"}).status_code == 302


def test_email_domain(app):
    app.config["ALLOWED_EMAIL_DOMAINS"] = ["uni.example"]
    r = app.test_client().post("/register", data={"username": "abc", "email": "a@x.ge", "password": "long-enough"})
    assert r.status_code == 200


def test_course_flow_and_permissions(app):
    a, b = signup(app, "nino"), signup(app, "gio")
    a.post("/", data={"name": "Data Structures", "faculty": "CS"})
    a.post("/course/1", data={"text": "Trees", "kind": "notes",
                             "file": (io.BytesIO(b"hello"), "ხეები.pdf")})
    page = b.get("/course/1").text
    assert "Trees" in page and "ხეები.pdf" in page
    r = b.get("/post/1/file")
    assert r.data == b"hello" and "attachment" in r.headers["Content-Disposition"]
    # not a member: cannot post, comment or vote
    assert b.post("/course/1", data={"text": "x"}).status_code == 403
    assert b.post("/post/1", data={"text": "x"}).status_code == 403
    assert b.post("/post/1/vote", data={"value": 1}).status_code == 403
    b.post("/course/1/membership")
    b.post("/post/1", data={"text": "thanks"})
    a.post("/post/1", data={"text": "np", "parent_id": 1})
    assert "np" in b.get("/post/1").text
    # other people's things are not yours to delete
    assert b.post("/post/1/delete").status_code == 403
    assert a.post("/comment/1/delete").status_code == 403
    assert b.get("/moderation").status_code == 403


def test_votes_toggle_and_sort(app):
    a = signup(app, "nino")
    a.post("/", data={"name": "DS", "faculty": "CS"})
    a.post("/course/1", data={"text": "first"}); a.post("/course/1", data={"text": "second"})
    score = lambda: _score(app, 1)
    a.post("/post/1/vote", data={"value": 1}); assert score() == 1
    top = a.get("/course/1?sort=top").text
    assert top.index("first") < top.index("second")
    a.post("/post/1/vote", data={"value": -1}); assert score() == -1
    a.post("/post/1/vote", data={"value": -1}); assert score() == 0


def _score(app, pid):
    with app.app_context():
        return db.session.get(Post, pid).score


def test_ephemeral_is_really_deleted(app):
    a = signup(app, "nino")
    a.post("/ephemeral", data={"text": "library?", "file": (io.BytesIO(b"x"), "a.txt")})
    a.post("/post/1", data={"text": "yes"})
    assert "library?" in a.get("/ephemeral").text
    assert len(os.listdir(app.config["UPLOAD_DIR"])) == 1
    with app.app_context():
        p = db.session.get(Post, 1)
        assert p.expires_at - p.created_at == timedelta(hours=24)
        p.expires_at = now() - timedelta(seconds=1); db.session.commit()
    assert a.get("/post/1").status_code == 404
    with app.app_context():
        assert not db.session.scalars(db.select(Post)).all()
        assert not db.session.scalars(db.select(Comment)).all()
    assert os.listdir(app.config["UPLOAD_DIR"]) == []


def test_reports(app):
    a, b = signup(app, "nino"), signup(app, "gio")
    a.post("/ephemeral", data={"text": "rude"})
    b.post("/post/1/report", data={"reason": "bullying"})
    assert app.test_cli_runner().invoke(args=["make-moderator", "gio"]).exit_code == 0
    assert "bullying" in b.get("/moderation").text
    assert b.post("/post/1/delete").status_code == 302
    assert a.get("/post/1").status_code == 404


def test_uploads_escaping_redirects(app):
    a = signup(app, "nino")
    a.post("/ephemeral", data={"text": "x", "file": (io.BytesIO(b"x"), "evil.html")})
    a.post("/ephemeral", data={"text": "<script>hi</script>"})
    page = a.get("/ephemeral").text
    assert "evil.html" not in page and "<script>hi" not in page
    assert a.post("/lang/en", data={"path": "//evil.com"}).headers["Location"] == "/"
    assert "Everything here is deleted" in a.get("/ephemeral").text


def test_csrf_is_on(app):
    app.config["WTF_CSRF_ENABLED"] = True
    assert app.test_client().post("/login", data={}).status_code == 400
