import io
import os
from datetime import timedelta

import pytest

from ezo import create_app, db
from ezo.models import Comment, Course, EmailCode, Message, Post, User, now


@pytest.fixture
def app(tmp_path):
    app = create_app({"TESTING": True, "WTF_CSRF_ENABLED": False, "SECRET_KEY": "test",
                       "SQLALCHEMY_DATABASE_URI": os.environ.get("TEST_DATABASE_URL")
                       or f"sqlite:///{tmp_path}/t.db",
                       "UPLOAD_DIR": str(tmp_path / "up"), "ALLOWED_EMAIL_DOMAINS": []})
    with app.app_context():
        db.create_all()
    yield app
    with app.app_context():
        db.session.remove()
        db.drop_all()
        db.engine.dispose()


def signup(app, name):
    c = app.test_client()
    r = c.post("/register", data={"username": name, "email": f"{name}@x.ge", "password": "long-enough"})
    assert r.headers["Location"] == "/verify"
    assert c.post("/verify", data={"code": app.extensions["outbox"][-1]}).headers["Location"] == "/"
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
    b.post("/report/post/1", data={"reason": "bullying"})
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


def test_unverified_is_locked_out_and_code_limits(app):
    c = app.test_client()
    form = {"username": "nino", "email": "n@x.ge", "password": "long-enough"}
    c.post("/register", data=form)
    assert c.get("/").headers["Location"] == "/verify"
    assert c.post("/ephemeral", data={"text": "x"}).headers["Location"] == "/verify"
    code = app.extensions["outbox"][-1]
    for _ in range(5):
        c.post("/verify", data={"code": "nope"})
    assert c.post("/verify", data={"code": code}).status_code == 200  # locked
    c.post("/verify/resend")
    assert c.post("/verify", data={"code": app.extensions["outbox"][-1]}).status_code == 302
    # an unverified squatter can't block the owner of an address
    d, e = app.test_client(), app.test_client()
    d.post("/register", data={**form, "username": "squat", "email": "o@x.ge"})
    assert e.post("/register", data={**form, "username": "owner", "email": "o@x.ge"}).status_code == 302


def test_reset_logs_out_other_devices(app):
    a, b = signup(app, "nino"), app.test_client()
    n = len(app.extensions["outbox"])
    b.post("/forgot", data={"email": "nobody@x.ge"})
    assert len(app.extensions["outbox"]) == n
    b.post("/forgot", data={"email": "nino@x.ge"})
    r = b.post("/reset", data={"code": app.extensions["outbox"][-1], "password": "brand-new-pw"})
    assert r.headers["Location"] == "/login"
    assert a.get("/").status_code == 302
    assert b.post("/login", data={"username": "nino", "password": "brand-new-pw"}).status_code == 302


def test_login_limit(app):
    signup(app, "nino")
    c = app.test_client()
    for _ in range(8):
        c.post("/login", data={"username": "nino", "password": "bad"})
    assert c.post("/login", data={"username": "nino", "password": "long-enough"}).status_code == 200


def test_messages_and_blocking(app):
    a, b, x = signup(app, "nino"), signup(app, "gio"), signup(app, "eve")
    a.post("/messages/gio", data={"text": "secret hello"})
    assert 'class="badge">1<' in b.get("/").text
    assert "secret hello" in b.get("/messages").text
    assert "secret hello" in b.get("/messages/nino").text
    assert 'class="badge">1<' not in b.get("/").text
    assert b.get("/messages/nino?after=1").text.strip() == ""
    for url in ("/messages", "/messages/nino", "/messages/gio"):
        assert "secret hello" not in x.get(url).text
    b.post("/u/nino/block")
    assert a.post("/messages/gio", data={"text": "again"}).status_code == 403


def test_follow_replies_and_profile(app):
    a, b = signup(app, "nino"), signup(app, "gio")
    b.post("/ephemeral", data={"text": "from gio"})
    assert "from gio" not in a.get("/ephemeral?show=following").text
    a.post("/u/gio/follow")
    assert "from gio" in a.get("/ephemeral?show=following").text
    a.post("/post/1", data={"text": "my answer"})
    assert 'class="badge">1<' in b.get("/").text
    assert "my answer" in b.get("/replies").text
    assert 'class="badge">1<' not in b.get("/").text
    assert "from gio" in a.get("/u/gio").text


def test_partners_match_only_when_mutual(app):
    a, b = signup(app, "nino"), signup(app, "gio")
    assert signup(app, "eve").get("/").status_code == 200
    a.post("/", data={"name": "DS", "faculty": "CS"}); b.post("/course/1/membership")
    card = {"good_at": "theory", "needs": "trees", "free": "Tuesday"}
    a.post("/course/1/partners", data=card)
    assert "theory" not in b.get("/course/1/partners").text  # need a card to browse
    b.post("/course/1/partners", data=card)
    with app.app_context():
        ids = {u.username: u.id for u in db.session.scalars(db.select(User))}
    go = "/course/1/partners/answer"
    a.post(go, data={"user_id": ids["gio"], "answer": "yes"})
    assert "/messages/gio" not in a.get("/course/1/partners").text
    b.post(go, data={"user_id": ids["nino"], "answer": "yes"})
    assert "/messages/gio" in a.get("/course/1/partners").text
    assert "/messages/nino" in b.get("/course/1/partners").text


def test_photo_and_account_deletion(app):
    from PIL import Image
    a, b = signup(app, "nino"), signup(app, "gio")
    buf = io.BytesIO(); Image.new("RGBA", (500, 300), "red").save(buf, "PNG"); buf.seek(0)
    a.post("/settings", data={"bio": "hi", "photo": (buf, "me.png")})
    assert b.get("/u/nino/photo").mimetype == "image/jpeg"
    a.post("/settings", data={"bio": "hi", "photo": (io.BytesIO(b"<svg>"), "me.png")})
    b.post("/ephemeral", data={"text": "gio post"})
    a.post("/post/1", data={"text": "nino words"}); b.post("/post/1", data={"text": "kept", "parent_id": 1})
    a.post("/ephemeral", data={"text": "bye", "file": (io.BytesIO(b"x"), "a.txt")})
    b.post("/post/2", data={"text": "comment there"})
    a.post("/messages/gio", data={"text": "dm"})
    a.post("/settings/delete", data={"current": "wrong"})
    assert a.get("/").status_code == 200
    a.post("/settings/delete", data={"current": "long-enough"})
    assert a.get("/").status_code == 302
    page = b.get("/post/1").text
    assert "kept" in page and "nino words" not in page
    assert b.get("/post/2").status_code == 404 and os.listdir(app.config["UPLOAD_DIR"]) == []
    with app.app_context():
        assert not db.session.scalars(db.select(Message)).all()


def test_moderator_powers(app):
    a, b = signup(app, "nino"), signup(app, "gio")
    app.test_cli_runner().invoke(args=["make-moderator", "gio"])
    a.post("/", data={"name": "Junk", "faculty": "CS"}); a.post("/course/1", data={"text": "x"})
    a.post("/post/1", data={"text": "bad comment"})
    b.post("/report/comment/1", data={"reason": "r1"}); b.post("/report/person/1", data={"reason": "r2"})
    page = b.get("/moderation").text
    assert "r1" in page and "r2" in page and "bad comment" in page
    assert a.post("/course/1/delete").status_code == 403 and a.post("/u/gio/ban").status_code == 403
    b.post("/course/1/delete"); assert b.get("/course/1").status_code == 404
    b.post("/u/nino/ban"); assert a.get("/").status_code == 302


def test_pages_and_paging(app):
    a = signup(app, "nino")
    a.post("/", data={"name": "DS", "faculty": "CS"})
    with app.app_context():
        for i in range(35):
            db.session.add(Post(user_id=1, course_id=1, text=f"item-{i:02d}"))
        db.session.commit()
    assert "page=2" in a.get("/course/1?sort=new").text
    assert a.get("/course/1?page=2").text.count('class="post"') == 5
    for url in ("/rules", "/settings", "/u/nino", "/messages", "/replies"):
        assert a.get(url).status_code == 200
    for url in ("/login", "/register", "/forgot", "/rules"):
        assert app.test_client().get(url).status_code == 200
