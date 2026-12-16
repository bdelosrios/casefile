"""Settings of the open case-file manager. Everything that differs between a
laptop and a host comes from the environment (prototype D30)."""
import json
import os
from pathlib import Path

import dj_database_url

BASE_DIR = Path(__file__).resolve().parent.parent
VAR_DIR = Path(os.environ.get("VAR_DIR", BASE_DIR.parent / "var"))
VAR_DIR.mkdir(parents=True, exist_ok=True)

DEBUG = os.environ.get("DJANGO_DEBUG", "0") == "1"
DEV_KEYS = DEBUG  # kept apart from DEBUG, which test runners switch off
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")
if not SECRET_KEY:
    if not DEBUG:
        raise RuntimeError("DJANGO_SECRET_KEY is required when DJANGO_DEBUG is not 1")
    SECRET_KEY = "development-only-not-a-secret"
ALLOWED_HOSTS = [h for h in os.environ.get("ALLOWED_HOSTS", "localhost,127.0.0.1,testserver").split(",") if h]
CSRF_TRUSTED_ORIGINS = [o for o in os.environ.get("CSRF_TRUSTED_ORIGINS", "").split(",") if o]

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.staticfiles",
    "core",
    "casefiles",
    "companion",
    "oauth2_provider",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "core.text.LanguageMiddleware",
]
ROOT_URLCONF = "manager.urls"
WSGI_APPLICATION = "manager.wsgi.application"
TEMPLATES = [{"BACKEND": "django.template.backends.django.DjangoTemplates",
              "DIRS": [BASE_DIR / "templates"], "APP_DIRS": True,
              "OPTIONS": {"context_processors": [
                  "django.template.context_processors.request", "core.text.context"]}}]
DATABASES = {"default": dj_database_url.parse(
    os.environ.get("MANAGER_DATABASE_URL", f"sqlite:///{VAR_DIR / 'manager.sqlite3'}"),
    conn_max_age=60)}
AUTH_USER_MODEL = "core.User"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
     "OPTIONS": {"min_length": 10}},
]
SESSION_COOKIE_AGE = int(os.environ.get("SESSION_COOKIE_AGE", str(8 * 3600)))
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
# Cookies travel only over HTTPS unless debugging, or told so for a local run without TLS.
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = os.environ.get("COOKIES_OVER_HTTP", "0") != "1" and not DEBUG
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

USE_TZ = True
TIME_ZONE = "UTC"
LANGUAGE_CODE = "es-cl"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

# One repository per body, behind Django's storage interface (DS 10, art. 7):
# a folder here, object storage on a host.
MEDIA_ROOT = Path(os.environ.get("MANAGER_REPOSITORY", VAR_DIR / "repository"))
STORAGES = {
    "default": {"BACKEND": os.environ.get(
        "MANAGER_STORAGE_BACKEND", "django.core.files.storage.FileSystemStorage")},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}

# The other services, by address. The node is reached only through its public
# interface (invariant 1).
NODE_URL = os.environ.get("NODE_URL", "http://127.0.0.1:8001")
SIGNING_URL = os.environ.get("SIGNING_URL", "http://127.0.0.1:8002")
PUBLIC_URL = os.environ.get("MANAGER_PUBLIC_URL", "http://127.0.0.1:8000")
# Where a person's browser finds the other services (shown as links in the tour).
PUBLIC_LINKS = {"node": os.environ.get("NODE_PUBLIC_URL", NODE_URL),
                "second": os.environ.get("SECOND_PUBLIC_URL", "http://127.0.0.1:8003")}
# The screens are built by project/web into static/app (not committed).
STATICFILES_DIRS = [BASE_DIR / "static"]
WHITENOISE_USE_FINDERS = True
# The manager is its own authorization server for the MCP connector (D31): an
# official signs in here and consents; the assistant gets a token that is that
# person. Clients identify themselves with a client ID metadata document, and
# only the hosts listed may do so.
LOGIN_URL = "/entrar/"
OAUTH2_PROVIDER = {
    "SCOPES": {"casefile": "casefile"},        # the consent page shows its own Spanish text
    "DEFAULT_SCOPES": ["casefile"],
    "PKCE_REQUIRED": True,
    "COMPLIANT_BCP_RFC9700_PKCE_METHOD": True,
    "COMPLIANT_BCP_RFC9700_AUTHZ_RESPONSE_ISS": True,
    "CIMD_ENABLED": True,
    "CIMD_REGISTRATION_PERMISSION_CLASSES": ("oauth2_provider.cimd.HostAllowlistCIMDPermission",),
    "CIMD_ALLOWED_HOSTS": [h for h in os.environ.get(
        "MCP_CLIENT_HOSTS", "claude.ai").split(",") if h],
    "ALLOW_LOCALHOST_LOOPBACK": True,           # Claude Code listens on localhost, any port
    "OAUTH2_TOKEN_ENDPOINT_AUTH_METHODS_SUPPORTED": ["none"],
    "OAUTH2_RESPONSE_TYPES_SUPPORTED": ["code"],
    "OAUTH2_GRANT_TYPES_SUPPORTED": ["authorization_code", "refresh_token"],
    "ACCESS_TOKEN_EXPIRE_SECONDS": 3600,
    "ROTATE_REFRESH_TOKEN": True,
}

# Browser origins, besides Claude's, allowed to call the MCP connector.
MCP_ALLOWED_ORIGINS = [o for o in os.environ.get("MCP_ALLOWED_ORIGINS", "").split(",") if o]
# Private keys of the bodies this manager serves, as {"<body code>": "<key>"}.
MEMBER_KEYS = json.loads(os.environ.get("MANAGER_MEMBER_KEYS", "{}"))
# How long after logging in or confirming the password a person may sign.
APPROVAL_MAX_AGE = int(os.environ.get("APPROVAL_MAX_AGE", "300"))
