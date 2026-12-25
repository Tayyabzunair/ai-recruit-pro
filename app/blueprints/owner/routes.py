"""
Owner blueprint routes - dashboard, job management, candidates.
"""
from datetime import datetime, timedelta
from flask import g, render_template, redirect, url_for, flash, request, abort, send_from_directory, current_app
from flask_login import current_user
from sqlalchemy import func, desc
from loguru import logger

from app.blueprints.owner import owner_bp
from app.blueprints.owner.forms import JobForm
from app.extensions import db
from app.operations import audit
from app.services.billing import allow_opening
from app.models.job import Job
from app.models.user import User
from app.models.application import Application, ApplicationStatus
from app.utils.decorators import owner_required


@owner_bp.route('/dashboard')
@owner_required
def dashboard():
    """Owner main dashboard with stats."""
    active_jobs = Job.query.filter_by(posted_by_id=g.workspace, is_active=True).filter(
        db.or_(Job.deadline.is_(None), Job.deadline >= datetime.utcnow().date())).count()
    owned = Job.posted_by_id == g.workspace
    counts = dict(db.session.query(Application.status, func.count(Application.id))
                  .join(Job).filter(owned).group_by(Application.status).all())
    recent_applications = (Application.query.join(Job).filter(owned)
                           .order_by(desc(Application.applied_at)).limit(5).all())
    today = datetime.utcnow().date()
    days = [today - timedelta(days=i) for i in reversed(range(7))]
    seven_days_ago = datetime.combine(days[0], datetime.min.time())
    daily_apps = db.session.query(
        func.date(Application.applied_at).label('date'),
        func.count(Application.id).label('count')
    ).join(Job).filter(
        Job.posted_by_id == g.workspace,
        Application.applied_at >= seven_days_ago
    ).group_by(func.date(Application.applied_at)).all()

    totals = {str(day): count for day, count in daily_apps}
    chart = [(day.strftime('%a'), totals.get(day.isoformat(), 0)) for day in days]
    from app.models.application import HiringActivity
    from app.services.access import can
    queue = []
    if can('approve'):
        queue = (db.session.query(Application.id, Application.full_name, Job.title)
                 .join(Job, Application.job_id == Job.id)
                 .join(HiringActivity, HiringActivity.application_id == Application.id)
                 .filter(owned, HiringActivity.kind == 'Offer', HiringActivity.state == 'Draft')
                 .order_by(HiringActivity.created).limit(5).all())
    elif can('hire'):
        queue = (db.session.query(Application.id, Application.full_name, Job.title)
                 .join(Job, Application.job_id == Job.id)
                 .filter(owned, Application.follow_up <= today)
                 .order_by(Application.follow_up).limit(5).all())
    return render_template('owner/dashboard.html', active_jobs=active_jobs, queue=queue,
                           total_applications=sum(counts.values()), counts=counts,
                           pending_count=counts.get(ApplicationStatus.PENDING, 0),
                           hired_count=counts.get(ApplicationStatus.HIRED, 0),
                           recent_applications=recent_applications,
                           stages=ApplicationStatus.ALL, chart=chart,
                           peak=max([1, *totals.values()]))


@owner_bp.route('/jobs')
@owner_required
def jobs():
    """List all jobs posted by current owner."""
    page = request.args.get('page', 1, type=int)
    status_filter = request.args.get('status', 'all')

    query = Job.query.filter_by(posted_by_id=g.workspace)
    if status_filter == 'active':
        query = query.filter_by(is_active=True)
    elif status_filter == 'inactive':
        query = query.filter_by(is_active=False)

    jobs_page = query.order_by(desc(Job.created_at)).paginate(page=page, per_page=10, error_out=False)

    return render_template('owner/jobs.html', jobs=jobs_page, status_filter=status_filter)


@owner_bp.route('/jobs/new', methods=['GET', 'POST'])
@owner_required
def post_job():
    """Create new job posting."""
    form = JobForm()
    if form.validate_on_submit():
        if not allow_opening(g.workspace):
            flash('Active job limit reached. Close a job or contact your workspace admin.', 'warning')
            return redirect(url_for('owner.team'))
        job = Job(
            title=form.title.data,
            company=form.company.data or current_user.name,
            location=form.location.data,
            job_type=form.job_type.data,
            experience_level=form.experience_level.data,
            salary_min=form.salary_min.data,
            salary_max=form.salary_max.data,
            salary_currency=form.salary_currency.data,
            description=form.description.data,
            responsibilities=form.responsibilities.data,
            requirements=form.requirements.data,
            benefits=form.benefits.data,
            skills=form.skills.data,
            deadline=form.deadline.data,
            posted_by_id=g.workspace,
        )
        db.session.add(job)
        db.session.flush()
        audit('job_created', job.id)
        db.session.commit()
        logger.info(f'New job posted: {job.title} by user {current_user.id}')
        flash(f'Job "{job.title}" posted successfully!', 'success')
        return redirect(url_for('owner.jobs'))

    return render_template('owner/post_job.html', form=form, is_edit=False)


@owner_bp.route('/jobs/<int:job_id>/edit', methods=['GET', 'POST'])
@owner_required
def edit_job(job_id):
    """Edit an existing job posting."""
    job = Job.query.get_or_404(job_id)
    if job.posted_by_id != g.workspace:
        abort(403)

    form = JobForm(obj=job)

    if form.validate_on_submit():
        try:
            job.title = form.title.data
            job.company = form.company.data or current_user.name
            job.location = form.location.data
            job.job_type = form.job_type.data
            job.experience_level = form.experience_level.data
            job.salary_min = form.salary_min.data
            job.salary_max = form.salary_max.data
            job.salary_currency = form.salary_currency.data
            job.description = form.description.data
            job.responsibilities = form.responsibilities.data
            job.requirements = form.requirements.data
            job.benefits = form.benefits.data
            job.skills = form.skills.data
            job.deadline = form.deadline.data

            audit('job_edited', job.id)
            db.session.commit()
            logger.info(f'Job {job.id} updated by owner {current_user.id}')
            flash(f'Job "{job.title}" updated successfully!', 'success')
            return redirect(url_for('owner.jobs'))
        except Exception as e:
            db.session.rollback()
            logger.error(f'Failed to update job {job.id}: {type(e).__name__}')
            flash('Failed to update job. Please try again.', 'danger')

    return render_template('owner/post_job.html', form=form, is_edit=True, job=job)


@owner_bp.route('/jobs/<int:job_id>/delete', methods=['POST'])
@owner_required
def delete_job(job_id):
    """Delete job (cascades applications) + cleanup vector store."""
    job = Job.query.get_or_404(job_id)
    if job.posted_by_id != g.workspace:
        abort(403)

    from app.models.application import ResumeDraft
    ResumeDraft.query.filter_by(job_id=job.id).delete()
    title = job.title
    audit('job_deleted', job.id)
    from app.worker import enqueue
    for (key,) in db.session.query(Application.object_key).filter(
            Application.job_id == job.id, Application.object_key.isnot(None)):
        enqueue('erase', key=key)
    db.session.delete(job)
    db.session.commit()
    flash(f'Job "{title}" deleted.', 'info')
    return redirect(url_for('owner.jobs'))


@owner_bp.route('/jobs/<int:job_id>/toggle', methods=['POST'])
@owner_required
def toggle_job(job_id):
    """Activate/deactivate job."""
    job = Job.query.get_or_404(job_id)
    if job.posted_by_id != g.workspace:
        abort(403)

    if not job.is_active and not allow_opening(g.workspace):
        flash('Active job limit reached.', 'warning')
        return redirect(url_for('owner.team'))
    audit('job_toggled', job.id)
    job.is_active = not job.is_active
    db.session.commit()
    flash(f'Job {"activated" if job.is_active else "deactivated"}.', 'info')
    return redirect(url_for('owner.jobs'))


# ============================================================
# CANDIDATE MANAGEMENT
# ============================================================

@owner_bp.route('/candidates')
@owner_required
def candidates():
    """List all candidates who applied to owner's jobs."""
    page = request.args.get('page', 1, type=int)
    status_filter = request.args.get('status', 'all')
    job_filter = request.args.get('job_id', type=int)
    sort_by = request.args.get('sort', 'date')
    search = request.args.get('q', '').strip()[:120]

    query = Application.query.join(Job).filter(Job.posted_by_id == g.workspace)

    if search:
        query = query.filter(db.or_(*(column.icontains(search, autoescape=True) for column in (
            Application.full_name, Application.email, Application.skills, Job.title))))
    if status_filter != 'all':
        query = query.filter(Application.status == status_filter)
    if job_filter:
        query = query.filter(Application.job_id == job_filter)

    if sort_by == 'date':
        query = query.order_by(desc(Application.applied_at))
    else:
        query = query.order_by(desc(Application.match_score))

    applications = query.paginate(page=page, per_page=15, error_out=False)

    owner_jobs = Job.query.filter_by(posted_by_id=g.workspace).order_by(Job.title).all()

    return render_template('owner/candidates.html',
                           applications=applications,
                           owner_jobs=owner_jobs,
                           status_filter=status_filter,
                           job_filter=job_filter,
                           sort_by=sort_by, search=search,
                           statuses=ApplicationStatus.ALL)


@owner_bp.route('/candidates/<int:app_id>')
@owner_required
def candidate_detail(app_id):
    """View candidate application details."""
    application = Application.query.get_or_404(app_id)
    if application.job.posted_by_id != g.workspace:
        abort(403)

    from app.services.matcher import SkillMatcher
    skill_analysis = SkillMatcher.get_matched_skills(application.skills, application.skills_required if application.skills_required is not None else application.job.skills)

    return render_template('owner/candidate_detail.html',
                           application=application,
                           skill_analysis=skill_analysis,
                           statuses=ApplicationStatus.ALL)


@owner_bp.route('/candidates/<int:app_id>/status', methods=['POST'])
@owner_required
def update_status(app_id):
    from app.blueprints.owner.pipeline import save_application
    return save_application(app_id)


@owner_bp.route('/resume/<int:app_id>')
@owner_required
def view_resume(app_id):
    """Securely serve resume PDF."""
    application = Application.query.get_or_404(app_id)
    if application.job.posted_by_id != g.workspace:
        abort(403)

    audit('resume_downloaded', application.id)
    db.session.commit()
    if application.pdf or application.object_key:
        from app.services.documents import read
        from flask import send_file
        from io import BytesIO
        return send_file(BytesIO(application.pdf or read(application.object_key)), mimetype='application/pdf',
                         download_name='resume.pdf', as_attachment=True)
    if not application.resume_filename:
        abort(404)
    return send_from_directory(
        current_app.config['UPLOAD_FOLDER'],
        application.resume_filename,
        as_attachment=True
    )
