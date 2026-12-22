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
        if os.getenv('SPACE_HOST'):
            from werkzeug.middleware.proxy_fix import ProxyFix
            app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1)

    @app.get('/healthz')
    def live():
        return {'status': 'ok'}

    @app.get('/readyz')
    def ready():
        from sqlalchemy import text
        try:
            db.session.execute(text('SELECT embedding, pdf FROM applications LIMIT 0'))
            db.session.execute(text('SELECT token FROM resume_drafts LIMIT 0'))
        except Exception:
            db.session.rollback()
            return {'status': 'unavailable'}, 503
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
        response.headers['Referrer-Policy'] = 'same-origin'
        response.headers['Content-Security-Policy'] = "frame-ancestors 'self' https://huggingface.co"
        return response

    # Initialize extensions
    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    bcrypt.init_app(app)
    csrf.init_app(app)
    mail.init_app(app)

    # User loader
    from app.models.user import User

    @login_manager.user_loader
    def load_user(user_id):
        user = db.session.get(User, int(user_id))
        return user if user and user.is_active else None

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
