"""Operational records. Keep audit entries free of applicant content."""
from datetime import datetime
from uuid import uuid4
from app.extensions import db


class Audit(db.Model):
    __tablename__ = 'audit_events'
    id = db.Column(db.Integer, primary_key=True)
    actor = db.Column(db.Integer, index=True)
    action = db.Column(db.String(64), nullable=False)
    target = db.Column(db.Integer)
    occurred = db.Column(db.DateTime, default=datetime.utcnow, nullable=False, index=True)


class Task(db.Model):
    __tablename__ = 'work_queue'
    id = db.Column(db.String(32), primary_key=True, default=lambda: uuid4().hex)
    kind = db.Column(db.String(32), nullable=False)
    payload = db.Column(db.LargeBinary, nullable=False)
    attempts = db.Column(db.Integer, default=0, nullable=False)
    available = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    created = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)


class Window(db.Model):
    __tablename__ = 'request_windows'
    key = db.Column(db.String(64), primary_key=True)
    count = db.Column(db.Integer, nullable=False)
    expires = db.Column(db.Integer, nullable=False, index=True)


class Heartbeat(db.Model):
    __tablename__ = 'worker_health'
    id = db.Column(db.Integer, primary_key=True)
    seen = db.Column(db.DateTime, nullable=False)
