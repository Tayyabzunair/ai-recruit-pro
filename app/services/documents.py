"""Private document lifecycle. The SQL copy survives until verified archival."""
from datetime import datetime
from flask import current_app
from app.models import Application
from app.models.application import ResumeDraft
from app.operations import cipher
from app.services.resume_parser import ResumeParser, filter_upload


def parse(token):
    draft = ResumeDraft.query.filter_by(token=token, state='queued').filter(
        ResumeDraft.expires_at > datetime.utcnow()).with_for_update().first()
    if not draft:
        return
    try:
        text, pdf = filter_upload(draft.pdf)
    except ValueError:
        draft.state, draft.pdf = 'failed', b''
        return
    fields = ResumeParser.structured(text) if draft.ai_consent_at else ResumeParser._empty_data()
    draft.pdf, draft.text = pdf, text[:10000]
    draft.fields, draft.summary, draft.state = fields, fields['summary'], 'ready'


def storage():
    import boto3
    return boto3.client('s3')


def location(key):
    bucket = current_app.config['RESUME_BUCKET']
    if not bucket or not key.startswith('resumes/'):
        raise RuntimeError('Private bucket unavailable')
    return dict(Bucket=bucket, Key=key)


def read(key):
    with storage().get_object(**location(key))['Body'] as body:
        return cipher().decrypt(body.read())


def archive(application_id, key):
    row = Application.query.filter_by(id=application_id, object_key=key).with_for_update().first()
    if row and row.pdf:
        storage().put_object(**location(key), Body=cipher().encrypt(row.pdf))
        if read(key) != row.pdf:
            raise RuntimeError('Document verification failed')
        row.pdf = None


def erase(key):
    storage().delete_object(**location(key))
