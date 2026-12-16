"""Shared fixtures: an invented municipality, its people, and stand-ins for the
other services. The real services are exercised in the end-to-end test."""
import os

os.environ.setdefault("DEFAULT_LANGUAGE", "es")   # the suites assert the Spanish messages

import datetime as dt
import importlib.util
from pathlib import Path

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.x509.oid import NameOID

from casefile_connector import generate_key, private_b64

spec = importlib.util.spec_from_file_location(
    "build_sample", Path(__file__).parents[2] / "format/samples/build_sample.py")
sample = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sample)

ROSA = {"identificador": "SIM-0000001", "nombre": "Rosa Fuentes Inventada", "relacion": "para"}
FOR_ROSA = {"nadie_en_particular": False, "personas": [ROSA]}


def pdf(title="Informe de la unidad de rentas", lines=("Texto de muestra.",)):
    return sample.pdf(title, list(lines))


class FakeSigningService:
    """Signs like the signing service does, with a chain made on the spot."""

    def __init__(self):
        def certificate(name, key, issuer_name, issuer_key, ca):
            now = dt.datetime.now(dt.timezone.utc)
            builder = (x509.CertificateBuilder().subject_name(name).issuer_name(issuer_name)
                       .public_key(key.public_key()).serial_number(x509.random_serial_number())
                       .not_valid_before(now - dt.timedelta(minutes=5))
                       .not_valid_after(now + dt.timedelta(days=2))
                       .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True)
                       .add_extension(x509.KeyUsage(
                           digital_signature=not ca, content_commitment=not ca,
                           key_encipherment=False, data_encipherment=False, key_agreement=False,
                           key_cert_sign=ca, crl_sign=ca, encipher_only=False,
                           decipher_only=False), critical=True))
            return builder.sign(issuer_key, hashes.SHA256())
        name = lambda cn: x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])  # noqa: E731
        root_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        root = certificate(name("Raíz de prueba"), root_key, name("Raíz de prueba"), root_key, True)
        seal = certificate(name("Sello de prueba"), self.key, name("Raíz de prueba"), root_key, False)
        pem = lambda c: c.public_bytes(serialization.Encoding.PEM).decode()  # noqa: E731
        self.root, self.chain, self.uses, self.fail = pem(root), [pem(seal), pem(root)], [], None

    def seal(self):
        return {"chain": self.chain}

    def sign_raw(self, data, **context):
        if self.fail:
            from casefile_signer import SigningError
            raise SigningError(self.fail)
        self.uses.append(context)
        return self.key.sign(data, padding.PKCS1v15(), hashes.SHA256())


class FakeNode:
    def __init__(self):
        self.calls, self.records = [], {}

    def register_case_file(self, uid, record):
        self.calls.append(("register", uid))
        self.records[uid] = record

    def ask(self, uid, **arguments):
        self.calls.append(("ask", uid, arguments))
        return {"id": len(self.calls), "status": "open", "asked": {"code": arguments["asked"],
                                                                   "name": "Otro organismo"}}


@pytest.fixture
def services_stub(monkeypatch, settings, tmp_path):
    """Storage in a temporary folder; the node and the signing service faked."""
    from casefiles import gateway
    settings.MEDIA_ROOT = tmp_path / "repository"
    settings.MEMBER_KEYS = {"MUN-99001": private_b64(generate_key()),
                            "MUN-99003": private_b64(generate_key())}
    signing, node = FakeSigningService(), FakeNode()
    monkeypatch.setattr(gateway, "signing", lambda body: signing)
    monkeypatch.setattr(gateway, "signing_root", lambda: signing.root)
    monkeypatch.setattr(gateway, "node", lambda body: node)
    return type("Stub", (), {"signing": signing, "node": node})


@pytest.fixture
def town(db, services_stub):
    from core.models import Body, Unit, User
    body = Body.objects.create(code="MUN-99001", name="Municipalidad de Valle Ejemplo (inventada)")
    rentas = Unit.objects.create(body=body, name="Rentas y patentes")
    obras = Unit.objects.create(body=body, name="Obras")

    def user(username, name, person_id, role="official", units=()):
        account = User.objects.create_user(username=username, password="clave-de-muestra-1",
                                           full_name=name, person_id=person_id, body=body,
                                           role=role)
        account.units.set(units)
        return account
    return type("Town", (), {
        "body": body, "rentas": rentas, "obras": obras,
        "carla": user("carla", "Carla Méndez Inventada", "SIM-0000101", units=[rentas]),
        "jorge": user("jorge", "Jorge Peña Inventado", "SIM-0000102", units=[rentas]),
        "olga": user("olga", "Olga Ríos Inventada", "SIM-0000103", units=[obras]),
        "admin": user("admin", "Ana Vidal Inventada", "SIM-0000100", role="admin"),
    })


@pytest.fixture
def case_file(town):
    from casefiles import services
    return services.create_case_file(
        town.carla, unit=town.rentas, procedure_code="MUESTRA-MEF-001",
        procedure_name="Patente de microempresa familiar",
        subject="Patente de microempresa familiar para panadería", concern=FOR_ROSA)
