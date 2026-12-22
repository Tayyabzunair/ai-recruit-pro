#!/usr/bin/env bash
set -euo pipefail
docker build -t ai-recruit-pro:rehearsal .
pg=$(docker run --rm -d -e POSTGRES_PASSWORD="$(openssl rand -hex 26)" postgres:16-alpine)
cleanup() {
  if [ -n "${server:-}" ]; then docker stop "$server" >/dev/null; fi
  docker stop "$pg" >/dev/null
}
trap cleanup EXIT
until docker exec "$pg" pg_isready -U postgres >/dev/null; do sleep 1; done
export DATABASE_URL="postgresql://postgres:$(docker exec "$pg" printenv POSTGRES_PASSWORD)@localhost:5432/postgres"
export SECRET_KEY="$(openssl rand -hex 38)"
export DATA_KEY="$(openssl rand -base64 32 | tr '+/' '-_')"
export MONITOR_TOKEN="$(openssl rand -hex 33)"
server=$(docker run -d --network container:"$pg" --rm -e DATABASE_URL -e SECRET_KEY -e DATA_KEY -e MONITOR_TOKEN -e PUBLIC_ORIGIN=https://localhost -e RECRUITER_EMAILS=owner@example.com -e MAIL_DEFAULT_SENDER=hr@example.com -e RESEND_API_KEY=offline-test ai-recruit-pro:rehearsal)
for attempt in {1..30}; do
  if docker exec "$server" python -c "import requests; requests.get('http://localhost:7860/readyz',timeout=3).raise_for_status()" 2>/dev/null; then
    break
  fi
  sleep 2
done

docker exec "$server" python -m flask --app run db check
docker exec -i "$server" python - <<'PY'
import os, requests, concurrent.futures
root='http://localhost:7860'
def probe(i):
    response=requests.get(root+['/readyz','/','/auth/login','/assets/portal.css'][i%4],timeout=10)
    assert response.status_code==200, response.status_code
    return response.elapsed.total_seconds()
with concurrent.futures.ThreadPoolExecutor(6) as pool:
    durations=sorted(pool.map(probe,range(100)))
print('HTTP requests', len(durations), 'p95 (s)', durations[94])
result=requests.get(root+'/ops/metrics',headers={'Authorization':'Bearer '+os.environ['MONITOR_TOKEN']}).json()
assert result['worker_healthy']
print(result)
from app.services.resume_parser import filter_upload
import pymupdf
with pymupdf.open() as doc:
    doc.new_page().insert_text((30,30),'Docker PDF smoke test')
    assert 'Docker PDF' in filter_upload(doc.tobytes())[0]
print('PDF process passed')
PY
docker exec "$pg" createdb -U postgres restore_test
docker exec "$pg" sh -c 'pg_dump -U postgres -Fc postgres | pg_restore --exit-on-error -U postgres -d restore_test'
docker exec "$pg" psql -U postgres -d restore_test -c 'SELECT version_num FROM alembic_version; SELECT count(*) FROM worker_health;'
