"""
Configuration classes for different environments.
"""
import os
from datetime import timedelta
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = os.path.abspath(os.path.dirname(os.path.dirname(__file__)))


class Config:
    """Base configuration."""
    # Flask
    SECRET_KEY = os.environ.get('SECRET_KEY') or 'dev-secret-change-in-prod'
    
    # Database
    SQLALCHEMY_DATABASE_URI = os.environ.get('DATABASE_URL') or \
        f'sqlite:///{os.path.join(BASE_DIR, "job_portal.db")}'
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    
    # Session
    PERMANENT_SESSION_LIFETIME = timedelta(days=7)
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax'
    
    # Upload
    UPLOAD_FOLDER = os.path.join(BASE_DIR, 'instance', 'legacy_uploads')
    MAX_CONTENT_LENGTH = int(os.environ.get('MAX_UPLOAD_SIZE_MB', 10)) * 1024 * 1024
    ALLOWED_EXTENSIONS = {'pdf'}
    
    # AI
    GENAI_API_KEY = os.environ.get('GENAI_API_KEY')
    GEMINI_MODEL = os.getenv('GEMINI_MODEL', 'gemini-2.5-flash')
    EMBEDDING_MODEL = 'all-MiniLM-L6-v2'
    
    SEMANTIC_SEARCH = os.getenv('SEMANTIC_SEARCH') == '1'

    RELEASE = False
    WORKSPACE_INTEGRATIONS = os.getenv('WORKSPACE_INTEGRATIONS')
    STRIPE_SECRET_KEY = os.getenv('STRIPE_SECRET_KEY')
    STRIPE_PRICE_ID = os.getenv('STRIPE_PRICE_ID')
    FREE_JOB_LIMIT = int(os.getenv('FREE_JOB_LIMIT', '3'))
    RESUME_BUCKET = os.getenv("RESUME_BUCKET")
    WORKER_ENABLED = False
    DATA_KEY = os.getenv('DATA_KEY')
    RESEND_API_KEY = os.getenv('RESEND_API_KEY')
    RECRUITER_EMAILS = {x.strip().lower() for x in os.getenv('RECRUITER_EMAILS','').split(',') if x.strip()}
    MONITOR_TOKEN = os.getenv('MONITOR_TOKEN')
    PUBLIC_ORIGIN = os.getenv('PUBLIC_ORIGIN')
    SQLALCHEMY_ENGINE_OPTIONS = {'pool_pre_ping': True, 'hide_parameters': True}

    # Mail
    MAIL_SERVER = os.environ.get('MAIL_SERVER', 'smtp.gmail.com')
    MAIL_PORT = int(os.environ.get('MAIL_PORT', 587))
    MAIL_USE_TLS = os.environ.get('MAIL_USE_TLS', 'True') == 'True'
    MAIL_USERNAME = os.environ.get('MAIL_USERNAME')
    MAIL_PASSWORD = os.environ.get('MAIL_PASSWORD')
    MAIL_DEFAULT_SENDER = os.getenv('MAIL_DEFAULT_SENDER') or MAIL_USERNAME


class DevelopmentConfig(Config):
    DEBUG = True
    SESSION_COOKIE_SECURE = False


class ProductionConfig(Config):
    DEBUG = False
    SESSION_COOKIE_SECURE = True
    REMEMBER_COOKIE_SECURE = True
    REMEMBER_COOKIE_SAMESITE = 'Lax'
    PREFERRED_URL_SCHEME = 'https'
    SQLALCHEMY_ENGINE_OPTIONS = dict(Config.SQLALCHEMY_ENGINE_OPTIONS,
        connect_args={'connect_timeout': 10, 'sslrootcert': '/etc/ssl/certs/ca-certificates.crt'})
    RELEASE = True
    PERMANENT_SESSION_LIFETIME = timedelta(hours=8)
    WORKER_ENABLED = True
    SPACE_DOMAINS = (os.getenv('HF_SPACE_HOST') or os.getenv('SPACE_HOST') or '').split(',')
    PUBLIC_ORIGIN = Config.PUBLIC_ORIGIN or ('https://' + SPACE_DOMAINS[0] if SPACE_DOMAINS[0] else None)
    TRUSTED_HOSTS = [host.strip() for host in SPACE_DOMAINS if host.strip()] or None
    
    # Fix Render's postgres:// to postgresql://
    if Config.SQLALCHEMY_DATABASE_URI and \
       Config.SQLALCHEMY_DATABASE_URI.startswith('postgres://'):
        SQLALCHEMY_DATABASE_URI = Config.SQLALCHEMY_DATABASE_URI.replace(
            'postgres://', 'postgresql://', 1
        )


class DemoConfig(ProductionConfig):
    DEMO = True
    WORKSPACE_INTEGRATIONS = None
    SQLALCHEMY_ENGINE_OPTIONS = Config.SQLALCHEMY_ENGINE_OPTIONS
    RELEASE = WORKER_ENABLED = False
    RESEND_API_KEY = MONITOR_TOKEN = None
    SQLALCHEMY_DATABASE_URI = 'sqlite:////tmp/recruit-demo.db'
    MAIL_USERNAME = MAIL_PASSWORD = GENAI_API_KEY = None


class TestingConfig(Config):
    TESTING = True
    RESEND_API_KEY = MONITOR_TOKEN = None
    SEMANTIC_SEARCH = False
    MAIL_USERNAME = GENAI_API_KEY = None
    SQLALCHEMY_DATABASE_URI = 'sqlite:///:memory:'
    WTF_CSRF_ENABLED = False


config = {
    'development': DevelopmentConfig,
    'production': ProductionConfig,
    'demo': DemoConfig,
    'testing': TestingConfig,
    'default': DevelopmentConfig,
}
