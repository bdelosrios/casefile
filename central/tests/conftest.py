"""The tests call the WSGI application in-process. Django closes database
connections at the end of each request, which would close the test's own
connection (seen on PostgreSQL; SQLite did not show it). Django's test client
switches that off for the same reason; these tests do the same."""
import os

os.environ.setdefault("DEFAULT_LANGUAGE", "es")   # the suites assert the Spanish messages

import pytest
from django.core.signals import request_finished, request_started
from django.db import close_old_connections


@pytest.fixture(autouse=True)
def keep_the_test_connection():
    request_started.disconnect(close_old_connections)
    request_finished.disconnect(close_old_connections)
    yield
    request_started.connect(close_old_connections)
    request_finished.connect(close_old_connections)
