from datetime import datetime
from flask import request, abort, redirect, url_for, g, render_template
from flask_login import current_user
from sqlalchemy import func
from app.models import Application, Job
from app.models.application import HiringActivity as Activity
from app.blueprints.owner import owner_bp
from app.utils.decorators import owner_required
from app.extensions import db
from app.operations import audit
from app.services.access import can


@owner_bp.post('/candidates/<int:app_id>/activity')
@owner_required
def activity(app_id):
    row = Application.query.filter_by(id=app_id).with_for_update().first_or_404()
    if row.job.posted_by_id != g.workspace:
        abort(403)
    form = request.form
    action = form.get('action')
    details = form.get('details','').strip()
    if row.status in ('Rejected','Hired'):
        abort(409)
    if action in ('Interview','Offer'):
        if not 1 <= len(details) <= 2000:
            abort(400)
        item = Activity(application_id=row.id, actor=current_user.id, kind=action,
                        state='Draft', details=details)
        if action == 'Interview':
            try:
                item.starts = datetime.strptime(form.get('starts',''), '%Y-%m-%dT%H:%M')
            except ValueError:
                abort(400)
            if item.starts <= datetime.utcnow():
                abort(400)
            item.state = 'Scheduled'
        elif any(a.kind=='Offer' and a.state in ('Draft','Published','Accepted') for a in row.activities):
            abort(409)
        db.session.add(item)
    else:
        item = Activity.query.filter_by(application_id=row.id,id=form.get('id',type=int)).first_or_404()
        if action == 'publish' and not can('approve'):
            abort(403)
        if action == 'publish' and item.state == 'Draft':
            item.state = 'Published'
        elif action == 'cancel' and item.state in ('Draft','Scheduled','Published'):
            if item.state == 'Published' and not can('approve'):
                abort(403)
            item.state = 'Cancelled'
        elif action == 'score' and item.state == 'Scheduled' and item.starts <= datetime.utcnow():
            scores = {k:form.get(k,type=int) for k in ('Skills','Communication','Problem solving')}
            if any(s not in range(1,6) for s in scores.values()) or not 1 <= len(details) <= 2000:
                abort(400)
            item.scores, item.feedback, item.state = scores, details, 'Completed'
        else:
            abort(409)
    if action in ('Interview','publish','cancel') and (item.kind=='Interview' or action=='publish'):
        from app.services.email_service import send_email
        send_email('Recruitment update', row.candidate.email,
                   '<p>Your interview or offer has changed. Sign in and open My applications for details.</p>')
    audit('hiring_'+action,row.id)
    db.session.commit()
    return redirect(url_for('owner.candidate_detail',app_id=row.id))


@owner_bp.get('/insights')
@owner_required
def insights():
    jobs = db.session.query(Job.title,Application.status,func.count(Application.id)).join(
        Application,Application.job_id==Job.id).filter(Job.posted_by_id==g.workspace).group_by(
            Job.id,Job.title,Application.status).order_by(Job.title,Application.status).all()
    agenda = db.session.query(Activity,Application.full_name).join(
        Application,Activity.application_id==Application.id).join(Job,Application.job_id==Job.id).filter(
            Job.posted_by_id==g.workspace,Activity.state=='Scheduled').order_by(Activity.starts).limit(50)
    return render_template('owner/insights.html', jobs=jobs, agenda=agenda, now=datetime.utcnow())
