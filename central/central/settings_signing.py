import os

from .base import *  # noqa: F401,F403
from .base import database

INSTALLED_APPS = ["signing"]
ROOT_URLCONF = "signing.urls"
WSGI_APPLICATION = "central.wsgi.application"
DATABASES = database("SIGNING_DATABASE_URL", "signing")

# The key that encrypts the private keys at rest. In a real deployment the keys
# live in hardware; here they are kept in software and the README says so.
SIGNING_MASTER_KEY = os.environ.get("SIGNING_MASTER_KEY", "")
SIGNING_OPERATOR_TOKEN = os.environ.get("SIGNING_OPERATOR_TOKEN", "")
SIGNING_NAME = os.environ.get("SIGNING_NAME", "Servicio de firma simple (prototipo)")
# How old the signer's authentication may be when a signature is asked for.
APPROVAL_MAX_AGE = int(os.environ.get("APPROVAL_MAX_AGE", "300"))
