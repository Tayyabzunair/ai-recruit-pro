#!/bin/bash
set -eu
case "$FLASK_ENV" in
  production|demo) ;;
  *) echo "Use production or demo in the container" >&2; exit 1 ;;
esac
python -m flask --app run db upgrade
python -m flask --app run purge-drafts
web=(gunicorn --bind "0.0.0.0:${PORT:-7860}" --workers 1 --threads 4 --timeout 120 --error-logfile - run:app)
if [ "$FLASK_ENV" = demo ]; then exec "${web[@]}"; fi
python -m flask --app run work &
worker=$!
"${web[@]}" &
server=$!
trap 'kill -TERM "$worker" "$server" 2>/dev/null || true; wait; exit 0' TERM INT
wait -n || true
kill -TERM "$worker" "$server" 2>/dev/null || true
wait || true
exit 1
