"""Shared SQL throttles, audit trail and operational probes."""
import hashlib
import hmac
import secrets
import time
from datetime import datetime, timedelta
from urllib.parse import urlsplit, parse_qs

from cryptography.fernet import Fernet
from flask import abort, current_app, g, request, session
from flask_login import current_user
from loguru import logger
from sqlalchemy import text
from app.extensions import db
from app.models.operations import Audit, Window, Task, Heartbeat


def audit(action, target=None, actor=None):
    db.session.add(Audit(action=action, target=target, actor=actor if actor is not None
                         else getattr(current_user, 'id', None)))


def cipher():
    return Fernet(current_app.config['DATA_KEY'])


def check_release(config):
    required = ['PUBLIC_ORIGIN', 'RECRUITER_EMAILS', 'RESEND_API_KEY',
                'MAIL_DEFAULT_SENDER', 'DATA_KEY', 'MONITOR_TOKEN']
    missing = [name for name in required if not config.get(name)]
    if missing:
        raise RuntimeError('Missing production settings: ' + ', '.join(missing))
    Fernet(config['DATA_KEY'])
    if len(config['MONITOR_TOKEN']) < 32:
        raise RuntimeError('Use a random monitoring token of at least 32 characters')
    origin = urlsplit(config['PUBLIC_ORIGIN'])
    if origin.scheme != 'https' or not origin.hostname or origin.path or origin.query or origin.fragment or origin.username:
        raise RuntimeError('Use a canonical HTTPS origin without path')
    config['TRUSTED_HOSTS'] = config['TRUSTED_HOSTS'] or [origin.hostname]
    uri = urlsplit(config['SQLALCHEMY_DATABASE_URI'])
    if uri.hostname not in ('localhost', '127.0.0.1') and parse_qs(uri.query).get('sslmode') != ['verify-full']:
        raise RuntimeError('Remote PostgreSQL requires sslmode=verify-full')


def throttle(identity, limit, seconds=600):
    now = int(time.time())
    key = hmac.new(current_app.secret_key.encode(),
                   f'{request.endpoint}:{identity}:{now // seconds}'.encode(), hashlib.sha256).hexdigest()
    # Independent transaction so rejected or rolled-back requests count as attempts.
    with db.engine.begin() as conn:
        count = conn.execute(text("""
            INSERT INTO request_windows (key, count, expires) VALUES (:key, 1, :expires)
            ON CONFLICT (key) DO UPDATE SET count = request_windows.count + 1
            RETURNING count
        """), dict(key=key, expires=now + seconds)).scalar_one()
    if count > limit:
        abort(429)


def register_operations(app):
    from collections import deque
    from threading import Lock
    samples = deque(maxlen=1000)
    lock = Lock()

    @app.before_request
    def before():
        g.request_id = secrets.token_hex(12)
        g.started = time.monotonic()
        if request.method != 'POST' or not app.config['RELEASE']:
            return
        endpoint = request.endpoint or ''
        if endpoint.startswith('auth.'):
            throttle(request.remote_addr, 100)
            address = request.form.get('email', '').lower().strip()
            if address:
                throttle('email:' + address, 6)
            if current_user.is_authenticated:
                throttle('actor:' + str(current_user.id), 8)
            if 'challenge' in session:
                throttle('account:' + str(session['challenge'][0]), 8)
        elif current_user.is_authenticated:
            budget = {'candidate.apply': 8, 'chatbot.query': 30, 'chatbot.reindex': 2}
            throttle(f'user:{current_user.id}', budget.get(endpoint, 100))
        else:
            throttle(request.remote_addr, 60)

    @app.after_request
    def report(response):
        if hasattr(g, 'started'):
            response.headers['X-Request-ID'] = g.request_id
            if request.endpoint not in ('static', 'ready', 'live'):
                with lock:
                    samples.append((round((time.monotonic()-g.started)*1000, 2), response.status_code))
                logger.info('request={} route={} status={} ms={:.0f}', g.request_id,
                            request.endpoint, response.status_code, (time.monotonic()-g.started)*1000)
        if app.config['RELEASE']:
            response.headers['Strict-Transport-Security'] = 'max-age=31536000'
        return response

    @app.get('/ops/metrics')
    def metrics():
        token = app.config['MONITOR_TOKEN']
        if not token or not secrets.compare_digest(request.headers.get('Authorization','').encode(),
                                                   ('Bearer ' + token).encode()):
            abort(404)
        beat = db.session.get(Heartbeat, 1)
        oldest = db.session.query(db.func.min(Task.created)).filter(Task.available.isnot(None)).scalar()
        with lock:
            recent = list(samples)
        latency = sorted(ms for ms, _ in recent)
        by_kind = dict(db.session.query(Task.kind, db.func.count(Task.id)).filter(
            Task.available.isnot(None)).group_by(Task.kind).all())
        return dict(process_requests=len(recent), process_errors=sum(s >= 500 for _, s in recent),
                    process_p95_ms=latency[(len(latency)*95-1)//100] if latency else None,
                    queue_by_kind=by_kind, queued=Task.query.filter(Task.available.isnot(None)).count(),
                    failed=Task.query.filter(Task.available.is_(None)).count(),
                    oldest_seconds=int((datetime.utcnow()-oldest).total_seconds()) if oldest else 0,
                    worker_healthy=bool(beat and beat.seen > datetime.utcnow()-timedelta(minutes=5)))

    @app.errorhandler(429)
    def rate_limited(error):
        return 'Too many requests. Please try again in ten minutes.', 429, {'Retry-After':'600'}
