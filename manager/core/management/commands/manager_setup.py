"""Create a body with its units, people and a service account. Reads from
standard input: {"body": {"code", "name", "units": [..]}, "password",
"officials": [{"username", "name", "person_id", "role", "units"}],
"service_account": {"name", "key"},
"legal_sources": [{"key", "title", "citation", "url", "text"}],
"procedures": [{"data": <procedure file>, "published_by": <username>}]}"""
import hashlib
import json
import sys

from django.core.management.base import BaseCommand

from core.models import Body, ServiceAccount, Unit, User


class Command(BaseCommand):
    help = __doc__

    def handle(self, *args, **options):
        data = json.load(sys.stdin)
        body, _ = Body.objects.update_or_create(code=data["body"]["code"],
                                                defaults={"name": data["body"]["name"]})
        units = {name: Unit.objects.get_or_create(body=body, name=name)[0]
                 for name in data["body"].get("units", [])}
        for item in data.get("officials", []):
            user, _ = User.objects.update_or_create(username=item["username"], defaults={
                "full_name": item["name"], "person_id": item["person_id"], "body": body,
                "role": item.get("role", "official")})
            user.set_password(data["password"])
            user.save()
            user.units.set([units[name] for name in item.get("units", [])])
        account = data.get("service_account")
        if account:
            item, _ = ServiceAccount.objects.update_or_create(
                body=body, name=account["name"],
                defaults={"key_hash": hashlib.sha256(account["key"].encode()).hexdigest(),
                          "can_write": account.get("can_write", False)})
            item.units.set(units.values())
        from companion import services as companion
        from companion.models import Procedure
        setup = {"tipo": "maquina", "identificador": "instalacion", "nombre": "Instalación",
                 "organismo": body.code}
        if "connector_enabled" in data:
            from companion.models import ConnectorConfig
            ConnectorConfig.objects.update_or_create(
                body=body, defaults={"enabled": bool(data["connector_enabled"])})
        for item in data.get("legal_sources", []):
            # only the first time: a source the administrator replaced or deleted
            # is not brought back at the next start
            if not body.legal_sources.filter(key=item["key"]).exists():
                companion.add_source(body, setup, **item)
        for item in data.get("procedures", []):
            if not Procedure.objects.filter(body=body, code=item["data"]["codigo"]).exists():
                version = companion.propose(body, setup, item["data"])
                companion.publish(version, User.objects.get(username=item["published_by"]))
        self.stdout.write(f"body {body.code}: {body.users.count()} users, {len(units)} units")
