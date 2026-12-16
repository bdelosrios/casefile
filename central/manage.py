#!/usr/bin/env python
"""The central services. Two separate services share this codebase and nothing
else (prototype D36): each has its own settings, database and keys.

    CENTRAL_SERVICE=node     the exchange node
    CENTRAL_SERVICE=signing  the signing service
"""
import os
import sys

if __name__ == "__main__":
    service = os.environ.get("CENTRAL_SERVICE", "node")
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", f"central.settings_{service}")
    from django.core.management import execute_from_command_line
    execute_from_command_line(sys.argv)
