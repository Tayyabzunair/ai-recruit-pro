#!/bin/bash
set -eu
case "$FLASK_ENV" in
  production|demo) ;;
  *) echo "Use production or demo in the container" >&2; exit 1 ;;
esac
web=(gunicorn --bind "0.0.0.0:${PORT:-7860}" --workers 1 --threads 4 --timeout 120 --error-logfile - run:app)
case "${PROCESS_ROLE:-all}" in
  release)
    python -m flask --app run db upgrade
    python -m flask --app run purge-drafts
    exit 0
    ;;
  web)
    exec "${web[@]}"
    ;;
  worker)
    if [ "$FLASK_ENV" != production ]; then
      echo "The dedicated worker requires FLASK_ENV=production" >&2
      exit 1
    fi
    exec python -m flask --app run work
    ;;
  all)
    python -m flask --app run db upgrade
    python -m flask --app run purge-drafts
    if [ "$FLASK_ENV" = demo ]; then exec "${web[@]}"; fi
    ;;
  *)
    echo "Set PROCESS_ROLE to all, release, web, or worker" >&2
    exit 1
    ;;
esac
python -m flask --app run work &
worker=$!
"${web[@]}" &
server=$!
trap 'kill -TERM "$worker" "$server" 2>/dev/null || true; wait; exit 0' TERM INT
wait -n || true
kill -TERM "$worker" "$server" 2>/dev/null || true
wait || true
exit 1
