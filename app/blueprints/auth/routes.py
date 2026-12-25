"""
Authentication routes.
"""
from flask import render_template, redirect, url_for, flash, session
from flask_login import logout_user, login_required, current_user
from loguru import logger

from app.blueprints.auth import auth_bp
from app.blueprints.auth.forms import LoginForm, SignupForm
from app.extensions import db
from app.models.user import User
from flask import current_app
from app.operations import audit
from app.blueprints.auth.security import begin, finish, deliver_link, allowed
from sqlalchemy.exc import IntegrityError


@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        if current_user.is_owner:
            return redirect(url_for('owner.dashboard'))
        return redirect(url_for('candidate.dashboard'))
    
    form = LoginForm()
    if form.validate_on_submit():
        email = form.email.data.lower().strip()
        user = User.query.filter_by(email=email).first()
        
        if user and user.check_password(form.password.data):
            if not user.is_active:
                flash('Your account has been deactivated.', 'danger')
                return redirect(url_for('auth.login'))
            
            if current_app.config['RELEASE']:
                if not allowed(user):
                    return redirect(url_for('auth.login'))
                if not user.is_verified:
                    deliver_link(user, 'verify')
                    db.session.commit()
                    flash('Check your inbox to verify your email.', 'info')
                    return redirect(url_for('auth.login'))
                if user.is_owner or user.otp_secret:
                    return begin(user, False)
            return finish(user, form.remember_me.data and not current_app.config['RELEASE'])

        audit('login_failed', target=user.id if user else None)
        db.session.commit()
        flash('Invalid email or password.', 'danger')
        logger.warning('Failed login attempt')
    
    return render_template('auth/login.html', form=form)


@auth_bp.route('/signup', methods=['GET', 'POST'])
def signup():
    if current_user.is_authenticated:
        return redirect(url_for('main.index'))
    
    form = SignupForm()
    if form.validate_on_submit():
        user = User(
            name=form.name.data.strip(),
            email=form.email.data.lower().strip(),
            role=form.role.data
        )
        if current_app.config['RELEASE']:
            if user.is_owner and user.email not in current_app.config['RECRUITER_EMAILS']:
                flash('Recruiter access requires an approved email address.', 'danger')
                return render_template('auth/signup.html', form=form), 403
            if len(form.password.data) < 12:
                form.password.errors.append('Use at least 12 characters.')
                return render_template('auth/signup.html', form=form), 400
        user.set_password(form.password.data)
        
        db.session.add(user)
        try:
            db.session.flush()
            audit('account_created', actor=user.id)
            if current_app.config['RELEASE']:
                deliver_link(user, 'verify')
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            return redirect(url_for('auth.login'))
        if current_app.config['RELEASE']:
            flash('Check your inbox to verify your email.', 'info')
            return redirect(url_for('auth.login'))
        
        logger.info(f'New user registered: {user.id} ({user.role})')
        try:
            from app.services.email_service import EmailService
            EmailService.send_welcome(user)
        except Exception as e:
            logger.error(f'Welcome email failed: {type(e).__name__}')
        flash('Account created successfully! Please login.', 'success')
        return redirect(url_for('auth.login'))
    
    return render_template('auth/signup.html', form=form)


@auth_bp.route('/logout', methods=['POST'])
@login_required
def logout():
    logger.info(f'User logged out: {current_user.id}')
    audit('logout')
    db.session.commit()
    logout_user()
    session.pop('workspace', None)
    session.pop('chat_history', None)
    flash('You have been logged out.', 'info')
    return redirect(url_for('auth.login'))
