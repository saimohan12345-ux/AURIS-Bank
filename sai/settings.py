"""
Django settings for the AURIS AI-powered voice banking platform.

Secrets and environment-specific values are read from environment variables
(optionally loaded from a local .env file).  Nothing sensitive is hard-coded.
"""

import os
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

# Local development convenience.  A .env file is never required in production.
load_dotenv(BASE_DIR / '.env')


def env_bool(key, default=False):
    value = os.environ.get(key)
    if value is None or value == '':
        return default
    return value.strip().lower() in {'1', 'true', 'yes', 'on'}


def env_int(key, default):
    try:
        return int(os.environ.get(key, default))
    except (TypeError, ValueError):
        return default


def env_list(key, default=''):
    raw = os.environ.get(key, default) or ''
    return [item.strip() for item in raw.split(',') if item.strip()]


# --------------------------------------------------------------------------
# Core
# --------------------------------------------------------------------------
IS_VERCEL = bool(os.environ.get('VERCEL'))

DEBUG = env_bool('DJANGO_DEBUG', True)

SECRET_KEY = os.environ.get('DJANGO_SECRET_KEY', '').strip()
if not SECRET_KEY:
    if DEBUG:
        SECRET_KEY = 'django-insecure-local-development-only-key-do-not-use-in-production'
    else:
        raise ImproperlyConfigured(
            'DJANGO_SECRET_KEY must be set when DJANGO_DEBUG is False.'
        )

ALLOWED_HOSTS = env_list('DJANGO_ALLOWED_HOSTS', 'localhost,127.0.0.1,testserver,192.168.1.3,*')
if IS_VERCEL and '.vercel.app' not in ALLOWED_HOSTS and '*' not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append('.vercel.app')
_default_csrf = [
    'http://localhost:8000',
    'http://127.0.0.1:8000',
    'http://192.168.1.3:8000',
    'http://192.168.1.3',
]
CSRF_TRUSTED_ORIGINS = [
    item for item in (env_list('DJANGO_CSRF_TRUSTED_ORIGINS') or _default_csrf)
    if item.startswith(('http://', 'https://'))
]
for _origin in _default_csrf:
    if _origin not in CSRF_TRUSTED_ORIGINS:
        CSRF_TRUSTED_ORIGINS.append(_origin)
if IS_VERCEL and 'https://*.vercel.app' not in CSRF_TRUSTED_ORIGINS:
    CSRF_TRUSTED_ORIGINS.append('https://*.vercel.app')

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'users',
    'banking',
    'security',
    'telegram_notifications',
    'voice_assistant',
    'rag',
    'loans',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'security.middleware.AdminAuditMiddleware',
]

ROOT_URLCONF = 'sai.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': DEBUG and not IS_VERCEL,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'banking.context_processors.banking_context',
                'voice_assistant.context_processors.assistant_language',
            ],
            **({
                'loaders': [
                    ('django.template.loaders.cached.Loader', [
                        'django.template.loaders.filesystem.Loader',
                        'django.template.loaders.app_directories.Loader',
                    ]),
                ],
            } if (not DEBUG or IS_VERCEL) else {}),
        },
    },
]

WSGI_APPLICATION = 'sai.wsgi.application'
ASGI_APPLICATION = 'sai.asgi.application'

# --------------------------------------------------------------------------
# Database
# --------------------------------------------------------------------------
DATABASE_URL = os.environ.get('DATABASE_URL', '').strip()

if DATABASE_URL.startswith(('postgres://', 'postgresql://')):
    parsed = urlparse(DATABASE_URL)
    query = parse_qs(parsed.query)
    pg_options = {}
    if 'sslmode' in query and query['sslmode']:
        pg_options['sslmode'] = query['sslmode'][0]
    elif IS_VERCEL or 'neon.tech' in (parsed.hostname or ''):
        pg_options['sslmode'] = 'require'
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': parsed.path.lstrip('/'),
            'USER': parsed.username or '',
            'PASSWORD': parsed.password or '',
            'HOST': parsed.hostname or 'localhost',
            'PORT': str(parsed.port or 5432),
            'CONN_MAX_AGE': 60,
            'CONN_HEALTH_CHECKS': True,
            'OPTIONS': pg_options,
        }
    }
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': Path('/tmp/db.sqlite3') if IS_VERCEL else (BASE_DIR / 'db.sqlite3'),
            # SQLite needs a little patience when the outbox worker writes.
            'OPTIONS': {'timeout': 20},
        }
    }

# --------------------------------------------------------------------------
# Cache / sessions
# --------------------------------------------------------------------------
REDIS_URL = os.environ.get('REDIS_URL', '').strip()
if REDIS_URL:
    CACHES = {
        'default': {
            'BACKEND': 'django.core.cache.backends.redis.RedisCache',
            'LOCATION': REDIS_URL,
        }
    }
else:
    CACHES = {
        'default': {
            'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
            'LOCATION': 'sai-local-cache',
        }
    }

SESSION_ENGINE = 'django.contrib.sessions.backends.db'
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = 'Lax'
SESSION_COOKIE_AGE = 60 * 60 * 4          # 4 hours
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
CSRF_COOKIE_HTTPONLY = False              # JS reads the hidden form token
X_FRAME_OPTIONS = 'DENY'
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = 'same-origin'
SECURE_CROSS_ORIGIN_OPENER_POLICY = 'same-origin'
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
SECURE_SSL_REDIRECT = env_bool('DJANGO_SECURE_SSL_REDIRECT', False)

# --------------------------------------------------------------------------
# Authentication
# --------------------------------------------------------------------------
AUTHENTICATION_BACKENDS = [
    'users.auth_backends.EmailNameOrUsernameBackend',
    'django.contrib.auth.backends.ModelBackend',
]

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
     'OPTIONS': {'min_length': 10}},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

# --------------------------------------------------------------------------
# Internationalisation
# --------------------------------------------------------------------------
LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'Asia/Kolkata'
USE_I18N = True
USE_TZ = True

# --------------------------------------------------------------------------
# Static & media
# --------------------------------------------------------------------------
STATIC_URL = 'static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'
MEDIA_URL = '/media/'
WHITENOISE_USE_FINDERS = True
WHITENOISE_MAX_AGE = 86400 if (IS_VERCEL or not DEBUG) else 0
MEDIA_ROOT = Path('/tmp/media') if IS_VERCEL else (BASE_DIR / 'media')

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# --------------------------------------------------------------------------
# Email (password reset fallback).  DEV uses the console backend.
# --------------------------------------------------------------------------
EMAIL_HOST = os.environ.get('EMAIL_HOST', 'smtp.gmail.com')
EMAIL_PORT = env_int('EMAIL_PORT', 587)
EMAIL_USE_TLS = env_bool('EMAIL_USE_TLS', True)
EMAIL_HOST_USER = os.environ.get('EMAIL_HOST_USER', '').strip()
EMAIL_HOST_PASSWORD = os.environ.get('EMAIL_HOST_PASSWORD', '').strip()
DEFAULT_FROM_EMAIL = os.environ.get('DEFAULT_FROM_EMAIL', EMAIL_HOST_USER or 'no-reply@auris.local')

if EMAIL_HOST_USER and EMAIL_HOST_PASSWORD:
    EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'
else:
    EMAIL_BACKEND = 'django.core.mail.backends.console.EmailBackend'

# --------------------------------------------------------------------------
# Telegram
# --------------------------------------------------------------------------
TELEGRAM_BOT_TOKEN = os.environ.get('TELEGRAM_BOT_TOKEN', '').strip()
TELEGRAM_API_BASE = os.environ.get('TELEGRAM_API_BASE', 'https://api.telegram.org')
TELEGRAM_TIMEOUT = env_int('TELEGRAM_TIMEOUT', 10)
TELEGRAM_MAX_ATTEMPTS = env_int('TELEGRAM_MAX_ATTEMPTS', 5)
TELEGRAM_RETRY_BASE_SECONDS = env_int('TELEGRAM_RETRY_BASE_SECONDS', 30)

# --------------------------------------------------------------------------
# SMS OTP (optional dual-channel delivery alongside Telegram)
# Providers: twilio | fast2sms | webhook | (empty to disable)
# --------------------------------------------------------------------------
SMS_PROVIDER = os.environ.get('SMS_PROVIDER', '').strip().lower()
SMS_DEFAULT_COUNTRY_CODE = os.environ.get('SMS_DEFAULT_COUNTRY_CODE', '+91').strip()
SMS_TIMEOUT = env_int('SMS_TIMEOUT', 10)
TWILIO_ACCOUNT_SID = os.environ.get('TWILIO_ACCOUNT_SID', '').strip()
TWILIO_AUTH_TOKEN = os.environ.get('TWILIO_AUTH_TOKEN', '').strip()
TWILIO_FROM_NUMBER = os.environ.get('TWILIO_FROM_NUMBER', '').strip()
FAST2SMS_API_KEY = os.environ.get('FAST2SMS_API_KEY', '').strip()
SMS_WEBHOOK_URL = os.environ.get('SMS_WEBHOOK_URL', '').strip()
SMS_WEBHOOK_API_KEY = os.environ.get('SMS_WEBHOOK_API_KEY', '').strip()

# --------------------------------------------------------------------------
# OTP / authentication security
# --------------------------------------------------------------------------
OTP_VALIDITY_SECONDS = env_int('OTP_VALIDITY_SECONDS', 300)
OTP_MAX_ATTEMPTS = env_int('OTP_MAX_ATTEMPTS', 5)
OTP_RESEND_COOLDOWN_SECONDS = env_int('OTP_RESEND_COOLDOWN_SECONDS', 45)
OTP_MAX_RESENDS = env_int('OTP_MAX_RESENDS', 5)
OTP_HASH_ITERATIONS = env_int('OTP_HASH_ITERATIONS', 120000)

# Demo: show the OTP in the UI when Telegram delivery fails and DEBUG is on.
OTP_DEBUG_DISPLAY_ON_FAILURE = env_bool('OTP_DEBUG_DISPLAY_ON_FAILURE', True)

# Delivery channels used for OTP codes (comma-separated: email, telegram, sms).
# Defaults to email-only (Gmail SMTP) so OTPs never depend on Telegram.
OTP_CHANNELS = [c.strip().lower() for c in env_list('OTP_CHANNELS', 'email') if c.strip()]

# --------------------------------------------------------------------------
# Banking simulation
# --------------------------------------------------------------------------
DEMO_OPENING_BALANCE = os.environ.get('DEMO_OPENING_BALANCE', '25000.00')
DEFAULT_PER_TRANSACTION_LIMIT = os.environ.get('DEFAULT_PER_TRANSACTION_LIMIT', '500.00')
DEFAULT_DAILY_TRANSFER_LIMIT = os.environ.get('DEFAULT_DAILY_TRANSFER_LIMIT', '200000.00')
HIGH_VALUE_TRANSFER_THRESHOLD = os.environ.get('HIGH_VALUE_TRANSFER_THRESHOLD', '10000.00')
NEW_BENEFICIARY_COOLING_HOURS = env_int('NEW_BENEFICIARY_COOLING_HOURS', 24)
TRANSACTION_OTP_VALIDITY_SECONDS = env_int('TRANSACTION_OTP_VALIDITY_SECONDS', 300)

# --------------------------------------------------------------------------
# Transaction disputes (fraud / mistake reports raised from the chat)
# --------------------------------------------------------------------------
DISPUTE_WINDOW_DAYS = env_int('DISPUTE_WINDOW_DAYS', 30)
DISPUTE_MAX_PER_DAY = env_int('DISPUTE_MAX_PER_DAY', 5)
DISPUTE_OTP_VALIDITY_SECONDS = env_int('DISPUTE_OTP_VALIDITY_SECONDS', 300)

# --------------------------------------------------------------------------
# Fraud / rate limiting
# --------------------------------------------------------------------------
LOGIN_FAILURE_LIMIT = env_int('LOGIN_FAILURE_LIMIT', 5)
LOGIN_FAILURE_WINDOW_SECONDS = env_int('LOGIN_FAILURE_WINDOW_SECONDS', 900)
LOGIN_LOCKOUT_SECONDS = env_int('LOGIN_LOCKOUT_SECONDS', 300)
OTP_FAILURE_LIMIT = env_int('OTP_FAILURE_LIMIT', 5)
RATE_LIMIT_WINDOW_SECONDS = env_int('RATE_LIMIT_WINDOW_SECONDS', 300)

# --------------------------------------------------------------------------
# AI / RAG (all optional; deterministic fallbacks are used when unset)
# --------------------------------------------------------------------------
LLM_PROVIDER = os.environ.get('LLM_PROVIDER', '').strip().lower()
LLM_API_KEY = os.environ.get('LLM_API_KEY', '').strip()
LLM_MODEL = os.environ.get('LLM_MODEL', '').strip()
LLM_BASE_URL = os.environ.get('LLM_BASE_URL', '').strip()
LLM_TIMEOUT = env_int('LLM_TIMEOUT', 30)
LLM_MAX_TOKENS = env_int('LLM_MAX_TOKENS', 700)

EMBEDDING_PROVIDER = os.environ.get('EMBEDDING_PROVIDER', 'hashing').strip().lower()
EMBEDDING_MODEL = os.environ.get('EMBEDDING_MODEL', '').strip()
EMBEDDING_DIM = env_int('EMBEDDING_DIM', 512)
VECTOR_STORE_PATH = os.environ.get('VECTOR_STORE_PATH', '/tmp/vector_store' if IS_VERCEL else str(BASE_DIR / 'var' / 'vector_store'))
RAG_TOP_K = env_int('RAG_TOP_K', 4)
RAG_MIN_SCORE = float(os.environ.get('RAG_MIN_SCORE', '0.12'))
RAG_CHUNK_CHARS = env_int('RAG_CHUNK_CHARS', 900)
RAG_CHUNK_OVERLAP = env_int('RAG_CHUNK_OVERLAP', 150)

# Speech-to-text engine for the server-side fallback (browser STT is default).
# Telugu speech needs the server engine because Chrome has no Telugu recogniser.
STT_ENGINE = os.environ.get('STT_ENGINE', '').strip().lower()
WHISPER_MODEL = os.environ.get('WHISPER_MODEL', 'small')

# Server-side text-to-speech: "edge" (neural voices), "gtts" or "none".
# Used when the device has no system voice for the selected language.
TTS_ENGINE = os.environ.get('TTS_ENGINE', 'edge').strip().lower()

# Roles / groups seeded by `python manage.py setup_roles`
ROLE_CUSTOMER = 'Customer'
ROLE_SUPPORT = 'Support Administrator'
ROLE_LOAN_REVIEWER = 'Loan Reviewer'
ROLE_LOAN_APPROVER = 'Loan Approver'
ROLE_SYSTEM_ADMIN = 'System Administrator'
