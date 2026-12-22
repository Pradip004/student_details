import base64
import binascii
import os
import ssl
from pathlib import Path
from urllib.parse import urlsplit

from django.contrib.messages import constants as message_constants
from django.core.exceptions import ImproperlyConfigured


def _host_list(raw_value, default=""):
    values = []
    for item in (raw_value or default).split(","):
        candidate = item.strip()
        if not candidate:
            continue
        if "//" in candidate:
            candidate = urlsplit(candidate).netloc or candidate
        elif "/" in candidate:
            candidate = candidate.split("/", 1)[0]
        if candidate and candidate not in values:
            values.append(candidate)
    return values


def _mysql_ssl_context(ca_certificate_base64=None):
    if not ca_certificate_base64:
        return ssl.create_default_context()

    try:
        ca_certificate = base64.b64decode(
            ca_certificate_base64, validate=True
        ).decode("ascii")
        context = ssl.create_default_context(cadata=ca_certificate)
    except (binascii.Error, UnicodeDecodeError, ssl.SSLError, ValueError) as exc:
        raise ImproperlyConfigured(
            "DATABASE_SSL_CA_CERT_BASE64 must contain a base64-encoded PEM CA certificate."
        ) from exc

    context.check_hostname = False
    context.verify_flags &= ~ssl.VERIFY_X509_STRICT
    return context


BASE_DIR = Path(__file__).resolve().parent.parent
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "dev-only-insecure-key-change-me")
DEBUG = os.environ.get(
    "DJANGO_DEBUG", "false" if os.environ.get("VERCEL") else "true"
).lower() == "true"
ALLOWED_HOSTS = _host_list(os.environ.get("ALLOWED_HOSTS"), "localhost,127.0.0.1")
for host in (
    os.environ.get("VERCEL_URL"),
    os.environ.get("VERCEL_PROJECT_PRODUCTION_URL"),
    os.environ.get("VERCEL_BRANCH_URL"),
):
    if host and host not in ALLOWED_HOSTS:
        ALLOWED_HOSTS.append(host)


def _csrf_trusted_origins(hosts):
    origins = []
    for host in hosts:
        clean_host = host.strip()
        if not clean_host:
            continue
        if clean_host.startswith(("http://", "https://")):
            origin = clean_host
        else:
            origin = f"https://{clean_host}"
            if clean_host in {"localhost", "127.0.0.1"}:
                origins.append(f"http://{clean_host}")
        if origin not in origins:
            origins.append(origin)
    if any(".vercel.app" in host for host in hosts):
        origins.append("https://*.vercel.app")
    if any(".vercel.dev" in host for host in hosts):
        origins.append("https://*.vercel.dev")
    return origins


CSRF_TRUSTED_ORIGINS = _csrf_trusted_origins(
    _host_list(os.environ.get("CSRF_TRUSTED_ORIGINS"), "") + ALLOWED_HOSTS
)

INSTALLED_APPS = [
    "django.contrib.admin", "django.contrib.auth", "django.contrib.contenttypes",
    "django.contrib.sessions", "django.contrib.messages", "django.contrib.staticfiles",
    "students",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
ROOT_URLCONF = "student_ai.urls"
WSGI_APPLICATION = "student_ai.wsgi.application"
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "DIRS": [BASE_DIR / "templates"],
    "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.request",
        "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages",
    ]},
}]

DATABASE_URL = os.environ.get("DATABASE_URL")
if DATABASE_URL:
    if "${{" in DATABASE_URL or "}}" in DATABASE_URL:
        raise ImproperlyConfigured(
            "DATABASE_URL contains an unresolved environment-variable reference. "
            "Set a complete database URL in the deployment environment."
        )
    import dj_database_url

    DATABASES = {
        "default": dj_database_url.parse(
            DATABASE_URL, conn_max_age=600, ssl_require=not DEBUG)
    }
    if DATABASES["default"]["ENGINE"] == "django.db.backends.mysql" and not DEBUG:
        options = DATABASES["default"].setdefault("OPTIONS", {})
        options.pop("ssl_mode", None)
        options.pop("sslmode", None)
        options["ssl"] = _mysql_ssl_context(
            os.environ.get("DATABASE_SSL_CA_CERT_BASE64")
        )
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Kolkata"
USE_I18N = True
USE_TZ = True
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

MESSAGE_TAGS = {message_constants.ERROR: "danger"}
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "home"
LOGOUT_REDIRECT_URL = "login"

if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_SSL_REDIRECT = True
    SECURE_HSTS_SECONDS = 31536000

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434/api/generate")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "gemma3:4b")  # must match `ollama list`
OLLAMA_TIMEOUT = int(os.environ.get("OLLAMA_TIMEOUT", "120"))
AI_DEFAULT_LIMIT = 50
AI_MAX_RESULTS = 200