"""Register members and residents at the node from the command line: what the
operator does. Reads a JSON document from standard input:

    {"members": [{"code", "name", "system", "connector_url", "public_key"}],
     "residents": [{"identifier", "name", "password"}]}
"""
import json
import sys

from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand

from node.keys import pseudonym
from node.models import Member, Resident


class Command(BaseCommand):
    help = __doc__

    def handle(self, *args, **options):
        data = json.load(sys.stdin)
        for item in data.get("members", []):
            Member.objects.update_or_create(code=item["code"], defaults={
                "name": item["name"], "system_name": item.get("system", ""),
                "connector_url": item.get("connector_url", ""),
                "public_key": item["public_key"], "active": True})
        for item in data.get("residents", []):
            # Only the pseudonym is stored (prototype D27).
            Resident.objects.update_or_create(pseudonym=pseudonym(item["identifier"]), defaults={
                "name": item["name"], "password": make_password(item["password"])})
        self.stdout.write(f"members: {Member.objects.count()}, residents: {Resident.objects.count()}")
