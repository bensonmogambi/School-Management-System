"""Django settings for the School Management System.

Secrets and integration credentials come from environment variables (see .env.example).
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def env(name, default=None):
    return os.environ.get(name, default)


def env_bool(name, default=False):
    return env(name, str(default)).lower() in ("1", "true", "yes", "on")


# Load a local .env file if present (simple KEY=VALUE lines, no dependency needed).
_env_file = BASE_DIR / ".env"
if _env_file.exists():
    for _line in _env_file.read_text(encoding="utf-8").splitlines():
        _line = _line.strip()
        if _line and not _line.startswith("#") and "=" in _line:
            _k, _v = _line.split("=", 1)
            os.environ.setdefault(_k.strip(), _v.strip())

SECRET_KEY = env("DJANGO_SECRET_KEY", "dev-only-insecure-key-change-me")
DEBUG = env_bool("DJANGO_DEBUG", True)
ALLOWED_HOSTS = [h.strip() for h in env("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h.strip()]
CSRF_TRUSTED_ORIGINS = [o.strip() for o in env("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",") if o.strip()]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "core",
    "students",
    "academics",
    "attendance",
    "fees",
    "finance",
    "hr",
    "boarding",
    "transport",
    "gate",
    "operations",
    "portal",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "core.middleware.AuditUserMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "core.context_processors.school",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# SCHOOL_DB_* (not DB_*) so database variables set for other projects on the same machine are not picked up.
DATABASES = {
    "default": {
        "ENGINE": env("SCHOOL_DB_ENGINE", "django.db.backends.sqlite3"),
        "NAME": env("SCHOOL_DB_NAME", str(BASE_DIR / "db.sqlite3")),
        "USER": env("SCHOOL_DB_USER", ""),
        "PASSWORD": env("SCHOOL_DB_PASSWORD", ""),
        "HOST": env("SCHOOL_DB_HOST", ""),
        "PORT": env("SCHOOL_DB_PORT", ""),
    }
}

AUTH_USER_MODEL = "core.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
]

LANGUAGE_CODE = "en-gb"
TIME_ZONE = "Africa/Nairobi"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "home"
LOGOUT_REDIRECT_URL = "login"

SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG

# --- School ---------------------------------------------------------------
SCHOOL_NAME = env("SCHOOL_NAME", "Our School")
# Demo mode puts one-click sign-in buttons for the demo accounts on the login page. For sales demos only:
# never turn it on at a real school, because it shows usernames and signs in with the shared demo password.
DEMO_MODE = env_bool("DEMO_MODE", False)
DEMO_PASSWORD = "demo1234"
CURRENCY = "KES"

# --- SMS (Africa's Talking) -------------------------------------------------
# SMS_BACKEND: "console" (log only, default) or "africastalking"
SMS_BACKEND = env("SMS_BACKEND", "console")
AT_USERNAME = env("AT_USERNAME", "sandbox")
AT_API_KEY = env("AT_API_KEY", "")
AT_SENDER_ID = env("AT_SENDER_ID", "")

# --- M-Pesa (Safaricom Daraja) ----------------------------------------------
MPESA_ENV = env("MPESA_ENV", "sandbox")  # sandbox | production
MPESA_SHORTCODE = env("MPESA_SHORTCODE", "")
MPESA_CONSUMER_KEY = env("MPESA_CONSUMER_KEY", "")
MPESA_CONSUMER_SECRET = env("MPESA_CONSUMER_SECRET", "")
MPESA_PASSKEY = env("MPESA_PASSKEY", "")
MPESA_CALLBACK_BASE_URL = env("MPESA_CALLBACK_BASE_URL", "")
# Shared secret appended to callback URLs as ?token=... so only Safaricom (who knows the URL) can post.
MPESA_CALLBACK_TOKEN = env("MPESA_CALLBACK_TOKEN", "")

# --- Devices -----------------------------------------------------------------
# Biometric clocks and GPS trackers authenticate with per-device tokens stored in the database.

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "INFO"},
}
