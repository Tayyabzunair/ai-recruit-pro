"""
Application factory.
"""
import os
from flask import Flask
from loguru import logger

from app.config import config
from app.extensions import db, migrate, login_manager, bcrypt, csrf, mail


def create_app(config_name='development'):
    """Create and configure Flask app."""
    app = Flask(__name__, static_folder='assets', static_url_path='/assets')
    app.config.from_object(config[config_name])

    if config_name in ('demo', 'production'):
        if len(app.config['SECRET_KEY']) < 32:
            raise RuntimeError('Set a random SECRET_KEY of at least 32 characters')
        if config_name == 'production' and not app.config['SQLALCHEMY_DATABASE_URI'].startswith('postgresql://'):
            raise RuntimeError('Production requires a persistent PostgreSQL DATABASE_URL')
        if app.config['RELEASE']:
            from app.operations import check_release
            check_release(app.config)
        if os.getenv('SPACE_HOST') or os.getenv('HF_SPACE_HOST'):
            from werkzeug.middleware.proxy_fix import ProxyFix
            app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1)

    @app.get('/healthz')
    def live():
        return {'status': 'ok'}

    @app.get('/readyz')
    def ready():
        from sqlalchemy import text
        try:
            db.session.execute(text('SELECT embedding, pdf, skills_required, ai_consent_at, revision, follow_up FROM applications LIMIT 0'))
            db.session.execute(text('SELECT token, state, fields FROM resume_drafts LIMIT 0'))
            db.session.execute(text('SELECT object_key FROM applications LIMIT 0'))
            db.session.execute(text('SELECT role FROM membership LIMIT 0'))
            db.session.execute(text('SELECT scores FROM hiring_activity LIMIT 0'))
            db.session.execute(text('SELECT auth_version, otp_secret FROM users LIMIT 0'))
            db.session.execute(text('SELECT id FROM work_queue LIMIT 0'))
        except Exception:
            db.session.rollback()
            return {'status': 'unavailable'}, 503
        if app.config['WORKER_ENABLED']:
            from datetime import datetime, timedelta
            from app.models.operations import Heartbeat
            beat = db.session.get(Heartbeat, 1)
            if not beat or beat.seen < datetime.utcnow() - timedelta(minutes=5):
                return {'status': 'worker unavailable'}, 503
        return {'status': 'ready'}

    @app.cli.command('purge-drafts')
    def purge_drafts():
        from datetime import datetime
        from app.models.application import ResumeDraft
        ResumeDraft.query.filter(ResumeDraft.expires_at <= datetime.utcnow()).delete()
        db.session.commit()

    @app.after_request
    def response_headers(response):
        from flask import request
        if request.endpoint != 'static':
            response.headers['Cache-Control'] = 'private, no-store'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Referrer-Policy'] = 'strict-origin'
        response.headers['Content-Security-Policy'] = "default-src 'self'; base-uri 'none'; object-src 'none'; form-action 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self'; frame-ancestors 'self' https://huggingface.co"
        return response

    # Initialize extensions
    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    bcrypt.init_app(app)
    csrf.init_app(app)
    mail.init_app(app)

    from app.operations import register_operations
    register_operations(app)
    from app.services.integrations import register
    register(app)
    from app.maintenance import register_commands
    register_commands(app)

    @app.cli.command('work')
    def work():
        from app.worker import run
        run()

    # User loader
    from app.models.user import User

    @login_manager.user_loader
    def load_user(user_id):
        uid, _, version = user_id.partition(':')
        if not uid.isdecimal() or not (version or '0').isdecimal():
            return None
        user = db.session.get(User, int(uid))
        if not user or not user.is_active or user.auth_version != int(version or '0'):
            return None
        if app.config['RELEASE'] and (not user.is_verified or
                (user.is_owner and (not user.otp_secret or user.email not in app.config['RECRUITER_EMAILS']))):
            return None
        return user

    # Register blueprints
    from app.blueprints.auth import auth_bp
    from app.blueprints.main import main_bp
    from app.blueprints.owner import owner_bp
    from app.blueprints.candidate import candidate_bp
    from app.blueprints.chatbot import chatbot_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp, url_prefix='/auth')
    app.register_blueprint(owner_bp, url_prefix='/owner')
    app.register_blueprint(candidate_bp, url_prefix='/candidate')
    app.register_blueprint(chatbot_bp, url_prefix='/chat')

    if config_name == 'demo':
        from app.demo import enter_demo
        app.add_url_rule('/demo/<role>', view_func=enter_demo, methods=['POST'])

    # Template context processors
    register_context_processors(app)

    # Error handlers
    register_error_handlers(app)

    # Logging
    logger.info(f'App created with config: {config_name}')

    return app


def register_context_processors(app):
    """Inject global variables into all templates."""
    from datetime import datetime

    @app.context_processor
    def inject_globals():
        return {
            'current_year': datetime.utcnow().year,
            'app_name': 'AI Recruit Pro',
        }


def register_error_handlers(app):
    """Register error handler pages."""
    from flask import render_template

    @app.errorhandler(404)
    def not_found(e):
        return render_template('errors/404.html'), 404

    @app.errorhandler(500)
    def server_error(e):
        db.session.rollback()
        return render_template('errors/500.html'), 500

    @app.errorhandler(403)
    def forbidden(e):
        return render_template('errors/403.html'), 403

    @app.errorhandler(413)
    def file_too_large(e):
        from flask import flash, redirect, request
        flash('File too large! Maximum size is 10MB.', 'danger')
        return 'Request too large', 413
