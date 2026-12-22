"""A recruiter-scoped board, follow-up queue and stage-change history."""
import csv
import io
from datetime import date, datetime, timedelta

from flask import Response, abort, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy import case, func, or_
from sqlalchemy.orm import joinedload, load_only
from sqlalchemy.orm.exc import StaleDataError

from app.blueprints.owner import owner_bp
from app.extensions import db
from app.models import Application as A, Job
from app.models.application import ApplicationStatus as Status, StageChange
from app.operations import audit
from app.services.email_service import EmailService
from app.utils.decorators import owner_required

CLOSED = (Status.HIRED, Status.REJECTED)
PAGE_SIZE = 20


def scope():
    query = A.query.join(Job).filter(Job.posted_by_id == current_user.id)
    job_id = request.args.get('job_id', type=int)
    term = request.args.get('q', '').strip()[:120]
    if job_id:
        query = query.filter(A.job_id == job_id)
    if term:
        query = query.filter(or_(*(col.icontains(term, autoescape=True)
                                  for col in (A.full_name, A.skills, Job.title))))
    return query, job_id, term


def attention(today):
    return {
        'active': A.status.notin_(CLOSED),
        'overdue': A.follow_up < today,
        'today': A.follow_up == today,
        'waiting': db.and_(A.status.notin_(CLOSED),
                           A.stage_changed_at <= datetime.utcnow() - timedelta(days=7)),
    }


@owner_bp.get('/pipeline')
@owner_required
def pipeline():
    query, job_id, term = scope()
    now = datetime.utcnow()
    today = now.date()
    filters = attention(today)
    focus = request.args.get('focus', 'all')
    if focus not in filters:
        focus = 'all'
    stats = query.with_entities(func.count(A.id), *(
        func.count(case((condition, 1))) for condition in filters.values())).one()
    totals = dict(zip(['all', *filters], stats))
    if focus != 'all':
        query = query.filter(filters[focus])
    counts = dict(query.with_entities(A.status, func.count(A.id)).group_by(A.status).all())
    order = request.args.get('sort', 'due')
    sorts = {
        'due': [A.follow_up.asc().nullslast(), A.applied_at.asc()],
        'oldest': [A.applied_at.asc()],
        'recent': [A.applied_at.desc()],
        'coverage': [A.match_score.desc().nullslast()],
    }
    if order not in sorts:
        order = 'due'
    params = dict(job_id=job_id or '', q=term, sort=order, focus=focus)
    cards = query.options(
        load_only(A.id, A.status, A.full_name, A.applied_at, A.follow_up, A.next_action,
                  A.revision, A.stage_changed_at, A.match_score, A.skills, A.skills_required),
        joinedload(A.job).load_only(Job.title))
    lanes = []
    for stage in Status.ALL:
        count = counts.get(stage, 0)
        key = 'page_' + stage
        pages = max(1, (count + PAGE_SIZE - 1) // PAGE_SIZE)
        page = min(pages, max(1, request.args.get(key, 1, type=int)))
        if page > 1:
            params[key] = page
        items = (cards.filter(A.status == stage).order_by(*sorts[order], A.id)
                 .offset((page - 1) * PAGE_SIZE).limit(PAGE_SIZE).all()) if count else []
        lanes.append(dict(stage=stage, count=count, rows=items, page=page, pages=pages, key=key))
    jobs = Job.query.filter_by(posted_by_id=current_user.id).order_by(Job.title).all()
    return render_template('owner/pipeline.html', lanes=lanes, jobs=jobs, totals=totals,
                           params=params, stages=Status.ALL, now=now, today=today,
                           job_id=job_id, term=term, order=order, focus=focus)


def spreadsheet_text(text):
    value = ' '.join(text.split())
    return "'" + value if value.startswith(('=', '+', '-', '@')) else value


@owner_bp.get('/pipeline/report.csv')
@owner_required
def pipeline_report():
    query, _, _ = scope()
    today = datetime.utcnow().date()
    selected = attention(today).get(request.args.get('focus'))
    if selected is not None:
        query = query.filter(selected)
    rows = query.with_entities(
        Job.id, Job.title, A.status, func.count(A.id),
        func.count(case((A.follow_up < today, 1))),
        func.count(case((A.follow_up == today, 1)))
    ).group_by(Job.id, Job.title, A.status).order_by(Job.title, Job.id, A.status)
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['Date UTC', 'Job ID', 'Job title', 'Stage', 'Applications', 'Overdue', 'Due today'])
    for uid, title, status, total, late, due in rows:
        writer.writerow([today, uid, spreadsheet_text(title), status, total, late, due])
    audit('pipeline_report')
    db.session.commit()
    return Response(output.getvalue(), mimetype='text/csv', headers={
        'Content-Disposition': f'attachment; filename="pipeline-{today}.csv"'})


def save_application(app_id, board=False):
    row = A.query.filter_by(id=app_id).with_for_update().first_or_404()
    if row.job.posted_by_id != current_user.id:
        abort(403)

    def error(message, status=400):
        if board:
            return jsonify(error=message), status
        flash(message, 'danger')
        return redirect(url_for('owner.candidate_detail', app_id=app_id))

    conflict = 'This application changed in another tab. Refresh before editing.'
    if request.form.get('revision', type=int) != row.revision:
        return error(conflict, 409)
    stage = request.form.get('status')
    if stage not in Status.ALL:
        return error('Select a valid stage.')
    action = request.form.get('next_action', row.next_action or '').strip()
    due = request.form.get('follow_up', row.follow_up.isoformat() if row.follow_up else '')
    notes = request.form.get('notes', row.notes or '').strip()
    if stage in CLOSED:
        action, due = '', ''
    try:
        due = date.fromisoformat(due) if due else None
    except ValueError:
        return error('Choose a valid follow-up date.')
    if len(action) > 180 or len(notes) > 5000:
        return error('Use up to 180 characters for the action and 5,000 for notes.')
    old = row.status
    if old == stage and (row.next_action or '', row.follow_up, row.notes or '') == (action, due, notes):
        return error('No changes to save.')
    row.next_action = action or None
    row.follow_up = due
    row.notes = notes or None
    row.revision += 1
    if old != stage:
        row.status = stage
        row.stage_changed_at = datetime.utcnow()
        db.session.add(StageChange(application_id=row.id, actor_id=current_user.id,
                                   previous=old, stage=stage, changed_at=row.stage_changed_at))
        audit('status_' + stage, row.id)
        EmailService.send_status_update(row, old, stage)
    else:
        audit('follow_up_or_notes_edited', row.id)
    try:
        db.session.commit()
    except StaleDataError:
        db.session.rollback()
        return error(conflict, 409)
    message = f'Moved to {stage}.' if old != stage else 'Application updated.'
    flash(message, 'success')
    if board:
        return jsonify(saved=True)
    return redirect(url_for('owner.candidate_detail', app_id=app_id))


@owner_bp.post('/pipeline/<int:app_id>')
@owner_required
def pipeline_update(app_id):
    return save_application(app_id, board=True)
