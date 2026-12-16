"""Create this system's one official. Reads from standard input:
{"username", "name", "person_id", "password"}"""
import json
import sys

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = __doc__

    def handle(self, *args, **options):
        data = json.load(sys.stdin)
        user, _ = User.objects.update_or_create(username=data["username"], defaults={
            "first_name": data["name"], "last_name": data["person_id"]})
        user.set_password(data["password"])
        user.save()
        self.stdout.write(f"official: {user.username}")
