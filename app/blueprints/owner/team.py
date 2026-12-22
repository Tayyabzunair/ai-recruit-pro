from flask import abort, render_template, request, redirect, session, url_for, g, current_app, flash
from flask_login import current_user
from app.extensions import db
from app.models import Organization, Membership, User
from app.operations import audit
from app.services import billing
from app.utils.decorators import owner_required
from app.blueprints.owner import owner_bp


@owner_bp.before_app_request
def workspace():
    if request.blueprint not in ('owner', 'chatbot') or not current_user.is_authenticated or not current_user.is_owner:
        return
    uid = current_user.id
    g.workspace = session.get('workspace', uid)
    g.access = 'Admin'
    if g.workspace != uid:
        seat = db.session.get(Membership, (g.workspace, uid))
        if not seat or not seat.accepted:
            session.pop('workspace', None)
            abort(403)
        g.access = seat.role
        if request.method == 'POST' and request.endpoint not in ('owner.team','chatbot.query'):
            if g.access != 'Recruiter' or request.endpoint == 'owner.delete_job':
                abort(403)
    org = db.session.get(Organization, g.workspace)
    g.team_name = org.name if org else current_user.name


@owner_bp.route('/team', methods=['GET','POST'])
@owner_required
def team():
    uid = current_user.id
    if request.method == 'POST':
        action = request.form.get('action')
        target = request.form.get('target', type=int)
        if action == 'switch':
            if target != uid:
                seat = db.session.get(Membership, (target, uid))
                if not seat:
                    abort(403)
                seat.accepted = True
            session['workspace'] = target
            session.pop('chat_history', None)
        elif g.workspace != uid:
            abort(403)
        elif action == 'billing':
            return redirect(billing.checkout(uid), code=303)
        elif action == 'name':
            name = request.form.get('name','').strip()
            if not 1 <= len(name) <= 100:
                abort(400)
            db.session.merge(Organization(id=uid, name=name))
        elif action == 'invite':
            if current_app.config.get('DEMO'):
                abort(403)
            role = request.form.get('role')
            email = request.form.get('email','').strip().lower()
            user = User.query.filter_by(email=email).first()
            if not user or not user.is_owner or user.id == uid or not user.is_verified:
                flash('Choose another verified recruiter account.', 'warning')
                return redirect(url_for('owner.team'))
            if role not in ('Viewer','Recruiter'):
                abort(400)
            target = user.id
            if not db.session.get(Organization, uid):
                db.session.add(Organization(id=uid, name=current_user.name[:100]))
                db.session.flush()
            db.session.merge(Membership(organization_id=uid,user_id=target,role=role,accepted=False))
        elif action == 'remove':
            seat = Membership.query.filter_by(organization_id=uid,user_id=target).first_or_404()
            db.session.delete(seat)
        else:
            abort(400)
        audit('team_' + action, target)
        db.session.commit()
        return redirect(url_for('owner.team'))
    plan = None
    if uid == g.workspace and billing.enabled():
        plan = 'Team' if billing.paid(billing.subscriptions(db.session.get(Organization,uid))) else 'Free'
    return render_template('owner/team.html', plan=plan, usage=billing.count(uid) if plan else 0, memberships=Membership.query.filter_by(user_id=uid).all(),
                           seats=Membership.query.filter_by(organization_id=uid).all() if uid == g.workspace else [])
