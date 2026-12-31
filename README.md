# Ezo (ეზო)

A shared courtyard for university courses. Course groups keep notes, questions and
advice. **Ephemeral** is the corner where everything is deleted after 24 hours.

A rewrite of `ephemeral-connect` (2024).

## Run it

```
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
flask --app wsgi seed          # optional starter courses
flask --app wsgi run --debug
```

Open http://127.0.0.1:5000. The interface is in Georgian, with an English switch.

| Command | What it does |
|---|---|
| `flask --app wsgi make-moderator NAME` | Lets a user handle reports |
| `flask --app wsgi purge` | Deletes expired Ephemeral posts (run hourly on a server) |
| `pip install pytest && python -m pytest` | Runs the tests |

## Settings (environment variables)

| Name | Use |
|---|---|
| `SECRET_KEY` | Session key. If unset, a random one is created in `instance/` |
| `DATABASE_URL` | Defaults to SQLite in `instance/` |
| `ALLOWED_EMAIL_DOMAINS` | Comma-separated domains allowed to sign up. Empty allows any |
| `HTTPS_ONLY` | Set to `1` on a server with HTTPS |

## Before real students use it

- Verify email addresses. Sign-up checks the domain but doesn't send a code yet.
- Limit repeated login attempts.
- Add password reset, account deletion and database migrations.
