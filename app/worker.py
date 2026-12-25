"""Transactional outbox. Claims are held with PostgreSQL SKIP LOCKED."""
import json
import time
from datetime import datetime, timedelta
import requests
from flask import current_app
from loguru import logger
from app.extensions import db
from app.models import Application
from app.models.application import ResumeDraft
from app.models.operations import Audit, Heartbeat, Task, Window
from app.operations import cipher


def enqueue(kind, **data):
    db.session.add(Task(kind=kind, payload=cipher().encrypt(json.dumps(data).encode())))


def execute(task):
    data = json.loads(cipher().decrypt(task.payload))
    if task.kind in ('parse', 'archive', 'erase'):
        from app.services import documents
        getattr(documents, task.kind)(**data)
    elif task.kind == 'index':
        from app.services.vector_store import VectorStore
        row = db.session.get(Application, data['application_id'])
        if row and not VectorStore.index_application(row):
            raise RuntimeError('Embedding unavailable')
    elif task.kind == 'webhook':
        from app.services.integrations import deliver
        deliver(task.id, data)
    elif task.kind == 'email':
        if data.get('expires', float('inf')) < time.time():
            return
        data.pop('expires', None)
        result = requests.post('https://api.resend.com/emails', json=data,
            headers={'Authorization':'Bearer '+current_app.config['RESEND_API_KEY'],
                     'Idempotency-Key':'recruit-' + task.id},
            timeout=(4, 15), allow_redirects=False)
        if result.status_code not in (200, 201, 202):
            raise RuntimeError('Mail provider rejected delivery')
    else:
        raise ValueError('Unknown task')


def process_one():
    task = (Task.query.filter(Task.available <= datetime.utcnow())
            .order_by(Task.available).with_for_update(skip_locked=True).first())
    if task is None:
        db.session.rollback()
        return False
    try:
        with db.session.begin_nested():
            execute(task)
    except Exception as exc:
        task.attempts += 1
        task.available = (datetime.utcnow() + timedelta(seconds=10 * 2**task.attempts)
                          if task.attempts < 5 else None)
        logger.error('task={} kind={} attempt={} error={}', task.id, task.kind,
                     task.attempts, type(exc).__name__)
    else:
        db.session.delete(task)
    db.session.commit()
    return True


def maintain():
    now = datetime.utcnow()
    ResumeDraft.query.filter(ResumeDraft.expires_at <= now).delete()
    Window.query.filter(Window.expires < int(time.time())).delete()
    Task.query.filter(Task.kind != "erase", Task.available.is_(None), Task.created < now-timedelta(days=7)).delete()
    Audit.query.filter(Audit.occurred < now-timedelta(days=180)).delete()
    db.session.commit()


def run():
    next_cleanup = next_beat = 0
    while True:
        try:
            if time.monotonic() >= next_cleanup:
                maintain()
                next_cleanup = time.monotonic() + 900
            if time.monotonic() >= next_beat:
                db.session.merge(Heartbeat(id=1, seen=datetime.utcnow()))
                db.session.commit()
                next_beat = time.monotonic() + 20
            if not process_one():
                time.sleep(2)
        except Exception as exc:
            logger.error('Worker cycle failed: {}', type(exc).__name__)
            time.sleep(5)
        finally:
            db.session.remove()
