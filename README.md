# Ezo (ეზო)

A shared courtyard for university courses. Course groups keep notes, questions and
advice. **Ephemeral** is the corner where everything is deleted after 24 hours.

A rewrite of `ephemeral-connect` (2024).

## Run it

```
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
flask --app wsgi db upgrade    # creates the database
flask --app wsgi seed          # optional starter courses
flask --app wsgi run --debug
```

Open http://127.0.0.1:5000. Without an email server set up, **sign-up and reset codes
are printed in the terminal**. The interface is in Georgian, with an English switch.

If you ran the very first version, delete `instance/ezo.db` before `db upgrade`.

| Command | What it does |
|---|---|
| `flask --app wsgi make-moderator NAME` | Lets a user handle reports, delete courses and suspend accounts |
| `flask --app wsgi purge` | Deletes expired data now (also happens every 5 minutes while the site is used) |
| `flask --app wsgi db migrate -m "what changed"` | Run after editing `models.py`, then `db upgrade` |
| `pip install pytest && python -m pytest` | Runs the tests |

## Put it online

Use any host that runs a Dockerfile **and offers a persistent disk**, mounted at
`/app/instance`. Uploads are lost on hosts without one. The container updates the
database and starts the server by itself.

| Variable | Use |
|---|---|
| `SECRET_KEY` | Set a long random value and keep it private |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `MAIL_FROM` | Email account that sends the codes (STARTTLS, port 587). **Required for real users** |
| `ALLOWED_EMAIL_DOMAINS` | Comma-separated domains allowed to sign up. Empty allows any |
| `HTTPS_ONLY` | Set to `1` |
| `BEHIND_PROXY` | Set to `1` if the host puts a proxy in front (most do), or login limits treat everyone as one visitor. Leave unset otherwise |
| `DATABASE_URL` | Optional Postgres address. Defaults to SQLite, which is fine for a first launch |

Back up the disk (and Postgres, if used).

## Where things are

`ezo/models.py` tables, `routes.py` courses, posts and moderation, `account.py` sign-up and
settings, `people.py` profiles, messages and partners, `services.py` files, email and limits,
`i18n.py` all Georgian and English text.
