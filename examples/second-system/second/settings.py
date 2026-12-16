"""A second system, deliberately small and unrelated to the manager.

It stands for the software of another public body. It shares no code with the
manager except the connector and signing libraries, which any system may use,
and it keeps its own storage. It exists to show that the node works between two
different systems (ADR 0001)."""
import os
from pathlib import Path

import dj_database_url

BASE_DIR = Path(__file__).resolve().parent.parent
VAR_DIR = Path(os.environ.get("VAR_DIR", BASE_DIR.parent.parent / "var"))
VAR_DIR.mkdir(parents=True, exist_ok=True)
DEBUG = os.environ.get("DJANGO_DEBUG", "0") == "1"
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")
if not SECRET_KEY:
    if not DEBUG:
        raise RuntimeError("DJANGO_SECRET_KEY is required when DJANGO_DEBUG is not 1")
    SECRET_KEY = "development-only-not-a-secret"
ALLOWED_HOSTS = [h for h in os.environ.get("ALLOWED_HOSTS", "localhost,127.0.0.1,testserver").split(",") if h]
INSTALLED_APPS = ["django.contrib.auth", "django.contrib.contenttypes",
                  "django.contrib.sessions", "django.contrib.staticfiles", "second"]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
]
ROOT_URLCONF = "second.urls"
WSGI_APPLICATION = "second.wsgi.application"
TEMPLATES = [{"BACKEND": "django.template.backends.django.DjangoTemplates",
              "DIRS": [BASE_DIR / "templates"], "APP_DIRS": True, "OPTIONS": {}}]
DATABASES = {"default": dj_database_url.parse(
    os.environ.get("SECOND_DATABASE_URL", f"sqlite:///{VAR_DIR / 'second.sqlite3'}"))}
USE_TZ = True
TIME_ZONE = "UTC"
LANGUAGE_CODE = "es-cl"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
SESSION_COOKIE_SAMESITE = "Lax"
# Cookies travel only over HTTPS unless debugging, or told so for a local run without TLS.
SESSION_COOKIE_SECURE = os.environ.get("COOKIES_OVER_HTTP", "0") != "1" and not DEBUG
SESSION_COOKIE_NAME = "second_session"
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

ARCHIVE_DIR = Path(os.environ.get("SECOND_ARCHIVE", VAR_DIR / "second-archive"))
BODY_CODE = os.environ.get("SECOND_BODY_CODE", "SSA-99002")
BODY_NAME = os.environ.get("SECOND_BODY_NAME", "Autoridad Sanitaria de Ejemplo (inventada)")
# The type its reports carry in the other body's case file.
REPORT_TYPE = os.environ.get("SECOND_REPORT_TYPE", "informe")
MEMBER_KEY = os.environ.get("SECOND_MEMBER_KEY", "")
NODE_URL = os.environ.get("NODE_URL", "http://127.0.0.1:8001")
SIGNING_URL = os.environ.get("SIGNING_URL", "http://127.0.0.1:8002")
