"""
Candidate blueprint routes - browse jobs, apply, track applications.
"""
import secrets
from datetime import date, datetime, timedelta
from sqlalchemy.exc import IntegrityError
from email_validator import validate_email, EmailNotValidError
from app.models.application import ResumeDraft
from flask import render_template, redirect, url_for, flash, request, abort, current_app, session
from flask_login import current_user
from sqlalchemy import desc, or_
from loguru import logger

from app.blueprints.candidate import candidate_bp
from app.extensions import db
from app.models.job import Job
from app.models.application import Application, ApplicationStatus
from app.utils.decorators import candidate_required
from app.utils.validators import allowed_file
from app.services.resume_parser import ResumeParser, filter_upload
from app.operations import audit
from app.worker import enqueue
from app.services.matcher import SkillMatcher


def visible_jobs():
    examples = session.get('demo_examples')
    if current_app.config.get('DEMO') and examples:
        return Job.query.filter_by(posted_by_id=examples['recruiter'])
    return Job.query


@candidate_bp.route('/dashboard')
@candidate_required
def dashboard():
    """Candidate main dashboard."""
    recent_jobs = visible_jobs().filter_by(is_active=True).filter(or_(Job.deadline.is_(None), Job.deadline >= date.today())).order_by(desc(Job.created_at)).limit(6).all()

    my_apps = Application.query.filter_by(user_id=current_user.id).order_by(
        desc(Application.applied_at)
    ).limit(5).all()

    total_applied = Application.query.filter_by(user_id=current_user.id).count()
    interviews = Application.query.filter_by(
        user_id=current_user.id, status=ApplicationStatus.INTERVIEW
    ).count()
    shortlisted = Application.query.filter_by(
        user_id=current_user.id, status=ApplicationStatus.SHORTLISTED
    ).count()
    hired = Application.query.filter_by(
        user_id=current_user.id, status=ApplicationStatus.HIRED
    ).count()

    applied_job_ids = {a.job_id for a in Application.query.filter_by(user_id=current_user.id).all()}

    from app.models.application import HiringActivity
    upcoming = (db.session.query(HiringActivity, Job.title)
                .join(Application, HiringActivity.application_id == Application.id)
                .join(Job, Job.id == Application.job_id)
                .filter(Application.user_id == current_user.id,
                        or_(HiringActivity.state == 'Published',
                            db.and_(HiringActivity.state == 'Scheduled', HiringActivity.starts >= datetime.utcnow())))
                .order_by(HiringActivity.starts.asc().nullsfirst()).limit(4).all())
    return render_template('candidate/dashboard.html', upcoming=upcoming,
                           recent_jobs=recent_jobs,
                           my_applications=my_apps,
                           applied_job_ids=applied_job_ids,
                           total_applied=total_applied,
                           interviews=interviews,
                           shortlisted=shortlisted,
                           hired=hired)


@candidate_bp.route('/jobs')
@candidate_required
def jobs():
    """Browse all active jobs with filters."""
    page = request.args.get('page', 1, type=int)
    search = request.args.get('q', '').strip()
    location = request.args.get('location', '').strip()
    job_type = request.args.get('type', '')

    query = visible_jobs().filter_by(is_active=True).filter(or_(Job.deadline.is_(None), Job.deadline >= date.today()))

    if search:
        query = query.filter(or_(
            Job.title.ilike(f'%{search}%'),
            Job.skills.ilike(f'%{search}%'),
            Job.description.ilike(f'%{search}%'),
        ))
    if location:
        query = query.filter(Job.location.ilike(f'%{location}%'))
    if job_type:
        query = query.filter_by(job_type=job_type)

    jobs_page = query.order_by(desc(Job.created_at)).paginate(page=page, per_page=9, error_out=False)

    applied_job_ids = {a.job_id for a in Application.query.filter_by(user_id=current_user.id).all()}

    return render_template('candidate/jobs.html',
                           jobs=jobs_page,
                           applied_job_ids=applied_job_ids,
                           search=search,
                           location=location,
                           job_type=job_type)


@candidate_bp.route('/jobs/<int:job_id>')
@candidate_required
def job_detail(job_id):
    """Job detail view."""
    job = visible_jobs().filter(Job.id == job_id).first_or_404()
    already_applied = Application.query.filter_by(
        user_id=current_user.id, job_id=job_id
    ).first() is not None

    return render_template('candidate/job_detail.html', job=job, already_applied=already_applied)


@candidate_bp.route('/apply/<int:job_id>', methods=['GET', 'POST'])
@candidate_required
def apply(job_id):
    """Upload resume to apply."""
    job = visible_jobs().filter(Job.id == job_id).first_or_404()

    if not job.is_active or job.is_expired:
        flash('This job is no longer accepting applications.', 'warning')
        return redirect(url_for('candidate.jobs'))

    existing = Application.query.filter_by(user_id=current_user.id, job_id=job_id).first()
    if existing:
        flash('You have already applied to this job.', 'info')
        return redirect(url_for('candidate.my_applications'))

    if request.method == 'POST':
        if 'resume' not in request.files:
            flash('No file uploaded.', 'danger')
            return redirect(request.url)

        file = request.files['resume']
        if file.filename == '':
            flash('No file selected.', 'danger')
            return redirect(request.url)

        if not allowed_file(file.filename):
            flash('Only PDF files are allowed.', 'danger')
            return redirect(request.url)

        consent = datetime.utcnow() if current_app.config['GENAI_API_KEY'] and request.form.get('ai_consent') == 'yes' else None
        pdf = file.read()
        if current_app.config['WORKER_ENABLED']:
            draft = ResumeDraft(token=secrets.token_hex(32), user_id=current_user.id,
                                job_id=job.id, expires_at=datetime.utcnow()+timedelta(minutes=30),
                                pdf=pdf, text='', ai_consent_at=consent, state='queued')
            db.session.add(draft)
            enqueue('parse', token=draft.token)
            audit('draft_created', job.id)
            db.session.commit()
            return redirect(url_for('candidate.draft_status', token=draft.token))
        try:
            if current_app.config['RELEASE']:
                raw_text, pdf = filter_upload(pdf)
                data = ResumeParser.structured(raw_text) if consent else ResumeParser._empty_data()
            else:
                raw_text = ResumeParser.extract_text(pdf)
                if not raw_text:
                    raise ValueError('Invalid PDF')
                data = ResumeParser.structured(raw_text) if consent else ResumeParser._empty_data()
            if not data['full_name'] or data['full_name'] == 'Not Found':
                data['full_name'] = current_user.name
            if not data['email'] or data['email'] == 'Not Found':
                data['email'] = current_user.email
        except ValueError:
            flash('Upload a readable, unencrypted PDF with text (up to 30 pages).', 'danger')
            return redirect(request.url)

        now = datetime.utcnow()
        ResumeDraft.query.filter(ResumeDraft.expires_at <= now).delete()
        draft = ResumeDraft(token=secrets.token_hex(32), user_id=current_user.id,
                            job_id=job.id, expires_at=now + timedelta(minutes=30),
                            pdf=pdf, text=raw_text[:10000], summary=data['summary'], ai_consent_at=consent)
        audit('draft_created', job.id)
        db.session.add(draft)
        db.session.commit()
        return render_template('candidate/confirm_application.html',
                               job=job, data=data, draft_token=draft.token)

    return render_template('candidate/apply.html', job=job)


@candidate_bp.get('/draft/<token>')
@candidate_required
def draft_status(token):
    draft = ResumeDraft.query.filter_by(token=token, user_id=current_user.id).filter(
        ResumeDraft.expires_at > datetime.utcnow()).first_or_404()
    job = visible_jobs().filter(Job.id == draft.job_id).first_or_404()
    if draft.state == 'ready':
        data = dict(draft.fields or ResumeParser._empty_data())
        for field, fallback in [('full_name', current_user.name), ('email', current_user.email)]:
            if not data.get(field) or data[field] == 'Not Found':
                data[field] = fallback
        return render_template('candidate/confirm_application.html', job=job, data=data,
                               draft_token=draft.token)
    response = current_app.make_response(render_template('candidate/processing.html', job=job, draft=draft))
    if draft.state == 'queued':
        response.headers['Refresh'] = '5'
    return response


@candidate_bp.route('/apply/finalize', methods=['POST'])
@candidate_required
def finalize_application():
    """Save the application after confirmation and auto-index to vector store."""
    job_id = request.form.get('job_id', type=int)
    job = visible_jobs().filter(Job.id == job_id).with_for_update().first_or_404()

    existing = Application.query.filter_by(user_id=current_user.id, job_id=job_id).first()
    if existing:
        flash('Already applied to this job.', 'warning')
        return redirect(url_for('candidate.my_applications'))

    if not job.is_active or job.is_expired:
        abort(409)
    draft = ResumeDraft.query.filter_by(
        token=request.form.get('draft_token', ''), user_id=current_user.id,
        job_id=job.id).filter(ResumeDraft.expires_at > datetime.utcnow()).with_for_update().first()
    if not draft or draft.state != 'ready':
        abort(400, 'Upload expired or invalid. Please upload your PDF again.')
    skills = request.form.get('skills', '').strip()
    name = request.form.get('full_name', '').strip()
    phone = request.form.get('phone', '').strip()
    try:
        email = validate_email(request.form.get('email', ''), check_deliverability=False).normalized
        experience_years = float(request.form.get('experience_years', 0) or 0)
    except (ValueError, EmailNotValidError):
        abort(400)
    if not (0 <= experience_years <= 100 and 0 < len(name) <= 150
            and len(phone) <= 30 and len(email) <= 120 and 0 < len(skills) <= 3000
            and len(request.form.get('education', '')) <= 2000):
        abort(400)

    match_score = SkillMatcher.calculate_match(
        candidate_skills=skills,
        job_skills=job.skills,
    )

    application = Application(
        user_id=current_user.id,
        job_id=job_id,
        full_name=name, email=email, phone=phone,
        skills=skills,
        experience_years=experience_years,
        education=request.form.get('education'),
        ai_summary=draft.summary, skills_required=job.skills or '', ai_consent_at=draft.ai_consent_at,
        pdf=draft.pdf,
        resume_filename='resume.pdf',
        resume_text=draft.text,
        match_score=match_score,
        status=ApplicationStatus.PENDING, stage_changed_at=datetime.utcnow(),
    )

    from app.services.email_service import EmailService
    db.session.add(application)
    db.session.delete(draft)
    try:
        db.session.flush()
        audit('application_submitted', application.id)
        from app.services.integrations import publish
        publish(application,'application.submitted')
        if current_app.config['WORKER_ENABLED'] and current_app.config['RESUME_BUCKET']:
            application.object_key = 'resumes/' + secrets.token_hex(32)
            enqueue('archive', application_id=application.id, key=application.object_key)
        if current_app.config['WORKER_ENABLED'] and current_app.config['SEMANTIC_SEARCH']:
            enqueue('index', application_id=application.id)
        EmailService.send_application_confirmation(application)
        EmailService.send_application_received(application)
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        abort(409)

    if not current_app.config['WORKER_ENABLED'] and current_app.config['SEMANTIC_SEARCH']:
        try:
            from app.services.vector_store import VectorStore
            if VectorStore.index_application(application):
                db.session.commit()
        except Exception:
            db.session.rollback()
            logger.warning('Indexing deferred')

    logger.info(f'Application submitted: User {current_user.id} → Job {job_id}, score={match_score}')
    flash(f'Application submitted successfully! Match score: {match_score}%', 'success')
    return redirect(url_for('candidate.my_applications'))


# ============================================================
# MY APPLICATIONS — track all submitted applications
# ============================================================
@candidate_bp.route('/applications')
@candidate_required
def my_applications():
    """Show all applications submitted by the current candidate (paginated)."""
    page = request.args.get('page', 1, type=int)
    status_filter = request.args.get('status', '').strip()

    query = Application.query.filter_by(user_id=current_user.id)

    if status_filter in ApplicationStatus.ALL:
        query = query.filter_by(status=status_filter)

    selected = request.args.get('application',type=int)
    if selected:
        query = query.filter(Application.id == selected)
    # Paginate so template can use .items / .pages / .has_prev / .has_next
    applications = query.order_by(desc(Application.applied_at)).paginate(
        page=page, per_page=10, error_out=False
    )

    return render_template('candidate/my_applications.html',
                           drafts=ResumeDraft.query.filter_by(user_id=current_user.id).filter(
                               ResumeDraft.expires_at > datetime.utcnow(), ResumeDraft.fields.isnot(None) |
                               (ResumeDraft.state != 'ready')).order_by(ResumeDraft.expires_at.desc()).limit(10).all(),
                           applications=applications,
                           statuses=ApplicationStatus.ALL,
                           status_filter=status_filter)


@candidate_bp.route('/applications/<int:application_id>/withdraw', methods=['POST'])
@candidate_required
def withdraw_application(application_id):
    """Let a candidate withdraw a pending application."""
    application = Application.query.filter_by(id=application_id).with_for_update().first_or_404()

    # Ownership check
    if application.user_id != current_user.id:
        abort(403)

    # Only allow withdrawing if still pending
    if application.status != ApplicationStatus.PENDING:
        flash('You can only withdraw applications that are still pending.', 'warning')
        return redirect(url_for('candidate.my_applications'))

    try:
        audit('application_withdrawn', application.id)
        if application.object_key:
            enqueue('erase', key=application.object_key)
        db.session.delete(application)
        db.session.commit()
        flash('Application withdrawn successfully.', 'success')
    except Exception as e:
        db.session.rollback()
        logger.error(f'Withdraw failed: {type(e).__name__}')
        flash('Could not withdraw application. Please try again.', 'danger')

    return redirect(url_for('candidate.my_applications'))


@candidate_bp.post('/offers/<int:item_id>')
@candidate_required
def respond(item_id):
    from app.models.application import HiringActivity
    item = HiringActivity.query.join(Application).filter(
        Application.user_id == current_user.id, HiringActivity.id == item_id,
        HiringActivity.kind == 'Offer', HiringActivity.state == 'Published',
        Application.status.notin_(['Rejected','Hired'])).with_for_update().first_or_404()
    choice = request.form.get('choice')
    if choice not in ('Accepted','Declined'):
        abort(400)
    item.state = choice
    audit('offer_'+choice,item.application_id)
    db.session.commit()
    return redirect(url_for('candidate.my_applications'))


@candidate_bp.get('/interviews/<int:item_id>.ics')
@candidate_required
def calendar_file(item_id):
    from flask import Response
    from app.models.application import HiringActivity
    item = HiringActivity.query.join(Application).filter(
        Application.user_id == current_user.id, HiringActivity.id == item_id,
        HiringActivity.kind == 'Interview', HiringActivity.state == 'Scheduled').first_or_404()
    lines = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//AI Recruit Pro//Interviews//EN',
             'BEGIN:VEVENT', f'UID:interview-{item.id}-{item.created:%Y%m%d%H%M%S}@ai-recruit-pro',
             f'DTSTAMP:{datetime.utcnow():%Y%m%dT%H%M%SZ}', f'DTSTART:{item.starts:%Y%m%dT%H%M%SZ}',
             'DURATION:PT30M', 'SUMMARY:Job interview',
             'DESCRIPTION:Open My applications for meeting details.',
             'BEGIN:VALARM', 'TRIGGER:-PT15M', 'ACTION:DISPLAY', 'DESCRIPTION:Interview',
             'END:VALARM', 'END:VEVENT', 'END:VCALENDAR', '']
    return Response('\r\n'.join(lines), mimetype='text/calendar',
                    headers={'Content-Disposition':'attachment; filename="interview.ics"'})
