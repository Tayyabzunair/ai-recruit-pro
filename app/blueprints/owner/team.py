from flask import abort, render_template, request, redirect, session, url_for, g, current_app, flash
from flask_login import current_user
from sqlalchemy.orm import joinedload
from app.extensions import db
from app.models import Organization, Membership, User
from app.operations import audit
from app.services import billing
from app.services.access import ASSIGNABLE, PERMISSIONS, REQUIRED, ROLES, can
from app.utils.decorators import owner_required
from app.blueprints.owner import owner_bp


@owner_bp.app_context_processor
def permissions():
    return dict(can=can)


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
        if seat.role not in ASSIGNABLE:
            abort(403)
    if not can(REQUIRED.get(request.endpoint)):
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
                if not seat or seat.role not in ASSIGNABLE:
                    abort(403)
                seat.accepted = True
            session['workspace'] = target
            session.pop('chat_history', None)
        elif not can('admin'):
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
            if role not in ASSIGNABLE:
                abort(400)
            target = user.id
            if not db.session.get(Organization, uid):
                db.session.add(Organization(id=uid, name=current_user.name[:100]))
                db.session.flush()
            if db.session.get(Membership, (uid, target)):
                flash('This person already has a seat. Change their role in Members.', 'warning')
                return redirect(url_for('owner.team'))
            db.session.add(Membership(organization_id=uid,user_id=target,role=role,accepted=False))
        elif action == 'role':
            seat = Membership.query.filter_by(organization_id=uid,user_id=target).with_for_update().first_or_404()
            role = request.form.get('role')
            if role not in ASSIGNABLE:
                abort(400)
            if seat.role != role:
                audit('role_' + seat.role + '_to_' + role, target)
                seat.role = role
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
    memberships = Membership.query.options(joinedload(Membership.organization)).filter_by(user_id=uid).all()
    seats = []
    if can('admin'):
        seats = Membership.query.options(joinedload(Membership.user)).filter_by(
            organization_id=uid).order_by(Membership.user_id).all()
    return render_template('owner/team.html', roles=ROLES, assignable=ASSIGNABLE,
                           permissions=PERMISSIONS, plan=plan, usage=billing.count(uid) if plan else 0,
                           memberships=memberships, seats=seats)
