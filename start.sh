#!/bin/sh
# Update the database, then serve.
set -e
flask --app wsgi db upgrade
exec gunicorn --preload --workers "${WEB_WORKERS:-2}" --threads 4 --bind "0.0.0.0:${PORT:-8000}" wsgi:app
