import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE",
                      f"central.settings_{os.environ.get('CENTRAL_SERVICE', 'node')}")
application = get_wsgi_application()
