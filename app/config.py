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
    SQLALCHEMY_ENGINE_OPTIONS = {'pool_pre_ping': True}

    # Mail
    MAIL_SERVER = os.environ.get('MAIL_SERVER', 'smtp.gmail.com')
    MAIL_PORT = int(os.environ.get('MAIL_PORT', 587))
    MAIL_USE_TLS = os.environ.get('MAIL_USE_TLS', 'True') == 'True'
    MAIL_USERNAME = os.environ.get('MAIL_USERNAME')
    MAIL_PASSWORD = os.environ.get('MAIL_PASSWORD')
    MAIL_DEFAULT_SENDER = MAIL_USERNAME


class DevelopmentConfig(Config):
    DEBUG = True
    SESSION_COOKIE_SECURE = False


class ProductionConfig(Config):
    DEBUG = False
    SESSION_COOKIE_SECURE = True
    REMEMBER_COOKIE_SECURE = True
    REMEMBER_COOKIE_SAMESITE = 'Lax'
    PREFERRED_URL_SCHEME = 'https'
    TRUSTED_HOSTS = [os.environ['SPACE_HOST']] if os.getenv('SPACE_HOST') else None
    
    # Fix Render's postgres:// to postgresql://
    if Config.SQLALCHEMY_DATABASE_URI and \
       Config.SQLALCHEMY_DATABASE_URI.startswith('postgres://'):
        SQLALCHEMY_DATABASE_URI = Config.SQLALCHEMY_DATABASE_URI.replace(
            'postgres://', 'postgresql://', 1
        )


class DemoConfig(ProductionConfig):
    DEMO = True
    SQLALCHEMY_DATABASE_URI = 'sqlite:////tmp/recruit-demo.db'
    MAIL_USERNAME = MAIL_PASSWORD = GENAI_API_KEY = None


class TestingConfig(Config):
    TESTING = True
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
