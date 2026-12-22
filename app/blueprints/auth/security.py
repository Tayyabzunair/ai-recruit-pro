"""Production account verification, recovery and authenticator enrollment."""
import base64
import hashlib
import io
import secrets
import time
from datetime import datetime
import pyotp
import qrcode
from qrcode.image.svg import SvgPathImage
from itsdangerous import URLSafeTimedSerializer, BadData
from flask import (abort, current_app, flash, redirect, render_template,
                   request, session, url_for)
from flask_login import current_user, login_user, login_required
from app.blueprints.auth import auth_bp
from app.extensions import db
from app.models import User
from app.models.operations import Audit
from app.operations import audit, cipher
from app.worker import enqueue


def allowed(user):
    return user.is_active and (not user.is_owner or user.email in current_app.config['RECRUITER_EMAILS'])


def serializer():
    return URLSafeTimedSerializer(current_app.secret_key, salt='account-links-v1')


def deliver_link(user, purpose):
    token = serializer().dumps([user.id, user.auth_version, purpose])
    link = current_app.config['PUBLIC_ORIGIN'] + url_for('auth.account_link', token=token)
    title = 'Verify your email' if purpose == 'verify' else 'Reset your password'
    enqueue('email', **{'from': current_app.config['MAIL_DEFAULT_SENDER'],
                        'to': [user.email], 'subject': title + ' · AI Recruit Pro',
                        'text': f'{title} within 30 minutes.\n\n{link}\n\nIgnore this message if you did not request it.',
                        'expires': time.time()+1800})


def locked(uid):
    return User.query.filter_by(id=uid).populate_existing().with_for_update().first()


def finish(user, remember=False):
    session.clear()
    session.permanent = current_app.config['RELEASE']
    user.last_login = datetime.utcnow()
    audit('login', actor=user.id)
    db.session.commit()
    login_user(user, remember=remember)
    return redirect(url_for('owner.dashboard' if user.is_owner else 'candidate.dashboard'))


def begin(user, remember):
    session.clear()
    session['challenge'] = [user.id, user.auth_version, time.time(), remember]
    if not user.otp_secret:
        # Encrypted, short-lived setup state. Persist only after proof of possession.
        session['enrollment'] = cipher().encrypt(pyotp.random_base32().encode()).decode()
    return redirect(url_for('auth.challenge'))


@auth_bp.before_request
def production_only():
    if request.endpoint in ('auth.challenge', 'auth.recover', 'auth.account_link', 'auth.security'):
        if not current_app.config['RELEASE']:
            abort(404)


@auth_bp.route('/recover', methods=['GET','POST'])
def recover():
    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        user = User.query.filter_by(email=email).first() if len(email) <= 120 else None
        if user and allowed(user):
            deliver_link(user, 'reset')
            audit('recovery_requested', target=user.id)
            db.session.commit()
        flash('If this account is eligible, a recovery link will arrive shortly.', 'info')
        return redirect(url_for('auth.login'))
    return render_template('auth/security.html', mode='recover', title='Recover your account')


@auth_bp.route('/account/<token>', methods=['GET','POST'])
def account_link(token):
    try:
        uid, version, purpose = serializer().loads(token, max_age=1800)
    except (BadData, ValueError, TypeError):
        abort(400, 'Invalid or expired link')
    user = locked(uid)
    if not user or user.auth_version != version or not allowed(user):
        abort(400, 'Invalid or expired link')
    if request.method == 'POST':
        password = request.form.get('password', '')
        if purpose == 'reset':
            if not (12 <= len(password) and len(password.encode()) <= 72):
                abort(400, 'Choose at least 12 characters and at most 72 UTF-8 bytes.')
            user.set_password(password)
        elif not password or len(password.encode()) > 72 or not user.check_password(password):
            abort(400, 'Confirm the password used to register.')
        user.is_verified = True
        user.auth_version += 1
        audit('email_verified' if purpose == 'verify' else 'password_reset', actor=user.id)
        db.session.commit()
        session.clear()
        flash('Account confirmed. Sign in to continue.', 'success')
        return redirect(url_for('auth.login'))
    return render_template('auth/security.html', mode=purpose,
                           title='Confirm email' if purpose == 'verify' else 'Choose a new password')


def digest(code):
    return hashlib.sha256(code.encode()).hexdigest()


def confirm(user, code):
    if len(code) == 6 and code.isascii() and code.isdigit():
        step = int(time.time() // 30)
        otp = pyotp.TOTP(cipher().decrypt(user.otp_secret).decode())
        for offset in (0, -1, 1):
            candidate = step + offset
            if candidate > (user.otp_step or 0) and secrets.compare_digest(otp.at(candidate*30), code):
                user.otp_step = candidate
                return True
    elif digest(code) in (user.recovery or []):
        user.recovery = [item for item in user.recovery if item != digest(code)]
        audit('recovery_code_used', actor=user.id)
        return True
    return False


@auth_bp.route('/challenge', methods=['GET','POST'])
def challenge():
    pending = session.get('challenge')
    if not pending or time.time() - pending[2] > 300:
        session.clear()
        return redirect(url_for('auth.login'))
    uid, version, _, remember = pending
    user = locked(uid)
    if not user or version != user.auth_version or not user.is_verified or not allowed(user):
        abort(403)
    enrolling = not user.otp_secret
    if enrolling:
        if 'enrollment' not in session:
            abort(403)
        user.otp_secret = session['enrollment'].encode()
    if request.method == 'POST':
        if confirm(user, request.form.get('code','').strip()):
            if enrolling:
                codes = [secrets.token_hex(10) for _ in range(8)]
                user.recovery = [digest(code) for code in codes]
                user.auth_version += 1
                audit('mfa_enabled', actor=user.id)
                finish(user)
                return render_template('auth/security.html', mode='codes', codes=codes,
                                       title='Save your recovery codes')
            return finish(user, remember)
        db.session.rollback()
        audit('mfa_failed', actor=uid)
        db.session.commit()
        flash('Invalid or already used code. Try the next code.', 'danger')
        return redirect(url_for('auth.challenge'))
    qr = None
    if enrolling:
        uri = pyotp.TOTP(cipher().decrypt(user.otp_secret).decode()).provisioning_uri(
            name=user.email, issuer_name='AI Recruit Pro')
        db.session.rollback()
        output = io.BytesIO()
        qrcode.make(uri, image_factory=SvgPathImage).save(output)
        qr = base64.b64encode(output.getvalue()).decode()
    return render_template('auth/security.html', mode='challenge', qr=qr,
                           title='Set up your authenticator' if enrolling else 'Two-step sign-in')


@auth_bp.route('/security', methods=['GET','POST'])
@login_required
def security():
    if request.method == 'POST':
        user = locked(current_user.id)
        password = request.form.get('password', '')
        if not password or len(password.encode()) > 72 or not user.check_password(password):
            abort(403)
        if user.otp_secret:
            if not confirm(user, request.form.get('code', '').strip()):
                abort(403)
            codes = [secrets.token_hex(10) for _ in range(8)]
            user.recovery = [digest(code) for code in codes]
            user.auth_version += 1
            audit('codes_rotated', actor=user.id)
            finish(user)
            return render_template('auth/security.html', mode='codes', codes=codes,
                                   title='Save your recovery codes')
        return begin(user, False)
    events = Audit.query.filter_by(actor=current_user.id).order_by(Audit.occurred.desc()).limit(20).all()
    return render_template('auth/security.html', mode='security', events=events, title='Account security')
