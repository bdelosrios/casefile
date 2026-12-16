"""Issue seals from the command line: what the operator does. Reads from
standard input: {"seals": [{"body_code", "body_name", "member_key"}]}"""
import json
import sys

from django.core.management.base import BaseCommand

from signing import services
from signing.models import Seal


class Command(BaseCommand):
    help = __doc__

    def handle(self, *args, **options):
        for item in json.load(sys.stdin).get("seals", []):
            existing = Seal.objects.filter(body_code=item["body_code"]).first()
            if existing and existing.member_key == item["member_key"]:
                continue
            services.issue_seal(**item)
        self.stdout.write(f"seals: {Seal.objects.count()}")
