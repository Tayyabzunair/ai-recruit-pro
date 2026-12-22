#!/bin/sh
set -eu
case "$FLASK_ENV" in
  production|demo) ;;
  *) echo "Use production or demo in the container" >&2; exit 1 ;;
esac
python -m flask --app run db upgrade
python -m flask --app run purge-drafts
exec gunicorn --bind "0.0.0.0:${PORT:-7860}" --workers 1 --threads 4 --timeout 120 --error-logfile - run:app
