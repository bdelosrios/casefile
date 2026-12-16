import os

from .base import *  # noqa: F401,F403
from .base import database

INSTALLED_APPS = ["django.contrib.staticfiles", "node"]
ROOT_URLCONF = "node.urls"
WSGI_APPLICATION = "central.wsgi.application"
DATABASES = database("NODE_DATABASE_URL", "node")

# Keys of the node. Without them it starts with keys it invents and says so:
# that is only good for tests.
NODE_PRIVATE_KEY = os.environ.get("NODE_PRIVATE_KEY", "")
NODE_PSEUDONYM_KEY = os.environ.get("NODE_PSEUDONYM_KEY", "")
NODE_OPERATOR_TOKEN = os.environ.get("NODE_OPERATOR_TOKEN", "")
NODE_NAME = os.environ.get("NODE_NAME", "Nodo de intercambio (prototipo)")
TICKET_LIFETIME = int(os.environ.get("TICKET_LIFETIME", "300"))
