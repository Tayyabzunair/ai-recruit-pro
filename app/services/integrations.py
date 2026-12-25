"""Workspace-specific read-only reporting and outbox delivery."""
import hashlib
import hmac
import json
import time
from urllib.parse import urlsplit

import requests
from flask import current_app, request, abort
from sqlalchemy import func
from app.extensions import db
from app.models import Application, Job
from app.worker import enqueue


def settings():
    return json.loads(current_app.config.get('WORKSPACE_INTEGRATIONS') or '{}')


def register(app):
    @app.get('/api/v1/workspaces/<int:uid>/pipeline')
    def report(uid):
        key = settings().get(str(uid), {}).get('token', '')
        if len(key) < 32 or not hmac.compare_digest(
                request.headers.get('Authorization','').encode(), ('Bearer '+key).encode()):
            abort(404)
        rows = db.session.query(Job.id,Application.status,func.count(Application.id)).join(
            Application,Application.job_id == Job.id).filter(Job.posted_by_id == uid).group_by(
            Job.id,Application.status).order_by(Job.id,Application.status)
        return dict(workspace=uid, counts=[dict(job_id=j,stage=s,count=n) for j,s,n in rows])


def publish(row, event):
    if not current_app.config['WORKER_ENABLED']:
        return
    uid = row.job.posted_by_id
    if settings().get(str(uid), {}).get('url'):
        enqueue('webhook', workspace=uid, event=event, job=row.job_id,
                application=row.id, revision=row.revision, stage=row.status)


def deliver(task_id, data):
    config = settings().get(str(data['workspace']), {})
    url, secret = config.get('url',''), config.get('secret','')
    if not url:
        return
    if urlsplit(url).scheme != 'https' or len(secret) < 32:
        raise ValueError('Invalid integration configuration')
    body = json.dumps(dict(data, id=task_id), sort_keys=True).encode()
    timestamp = str(int(time.time()))
    signature = hmac.new(secret.encode(),timestamp.encode()+b'.'+body,hashlib.sha256).hexdigest()
    response = requests.post(url, data=body, headers={'Content-Type':'application/json',
        'X-Recruit-Signature':signature, 'X-Recruit-Time':timestamp},
        timeout=(4,10), allow_redirects=False)
    if not 200 <= response.status_code < 300:
        raise RuntimeError('Webhook delivery failed')
