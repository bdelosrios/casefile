"""The signing service through its interface, and a PDF signed with it."""
import datetime as dt
import hashlib
import importlib.util
from pathlib import Path

import httpx
import pytest

from casefile_connector import generate_key, public_b64
from casefile_signer import Mark, SigningClient, SigningError, empty_fields, prepare, sign, verify
from central.wsgi import application
from signing import services
from signing.models import KeyUse, Seal

# The signature is asked for from a second thread, so the tests commit for real.
pytestmark = pytest.mark.django_db(transaction=True)
TRANSPORT = httpx.WSGITransport(app=application)
spec = importlib.util.spec_from_file_location(
    "build_sample", Path(__file__).parents[3] / "format/samples/build_sample.py")
sample = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sample)
PDF = sample.pdf("Informe de la unidad de rentas", ["Texto de muestra con eñes y acentos: año, revisión."])
CARLA = {"id": "SIM-0000101", "name": "Carla Méndez Inventada"}
JORGE = {"id": "SIM-0000102", "name": "Jorge Peña Inventado"}


def now():
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@pytest.fixture
def town():
    key = generate_key()
    services.issue_seal(body_code="MUN-99001", body_name="Municipalidad de Valle Ejemplo",
                        member_key=public_b64(key))
    return SigningClient("http://testserver", "MUN-99001", key, transport=TRANSPORT)


def signed(client, pdf, field, approver, **extra):
    return sign(pdf, field=field, client=client, approver=approver, approved_at=now(),
                document_hash=hashlib.sha256(pdf).hexdigest(), document="MUN-99001.X",
                body_name="Municipalidad de Valle Ejemplo", **extra)


def test_a_pdf_signed_with_the_seal_is_intact_and_one_changed_byte_breaks_it(town):
    frozen = prepare(PDF, [Mark("firma_1", 1, 72, 100)])
    assert empty_fields(frozen) == ["firma_1"]
    out = signed(town, frozen, "firma_1", CARLA)
    root = town.info()["root_certificate"]
    (result,) = verify(out, root)
    assert result["intact"] and result["valid"] and result["trusted"]
    assert result["signer"] == CARLA["name"] and result["kind"] == "simple"
    assert "Sello de Municipalidad de Valle Ejemplo" == result["seal"]

    broken = bytearray(out)
    broken[len(PDF) // 2] ^= 1
    (after,) = verify(bytes(broken), root)
    assert not after["intact"] and not after["valid"]


def test_a_second_signature_leaves_the_first_one_valid(town):
    """Prototype D15: every mark's place is fixed before the document is frozen."""
    frozen = prepare(PDF, [Mark("firma_1", 1, 72, 100), Mark("firma_2", 1, 320, 100)])
    first = signed(town, frozen, "firma_1", CARLA)
    second = signed(town, first, "firma_2", JORGE)
    results = verify(second, town.info()["root_certificate"])
    assert [(r["field"], r["intact"], r["valid"], r["signer"]) for r in results] == [
        ("firma_1", True, True, CARLA["name"]), ("firma_2", True, True, JORGE["name"])]
    assert empty_fields(second) == []


def test_a_seal_from_another_authority_is_not_trusted(town):
    out = signed(town, prepare(PDF, [Mark("firma_1", 1, 72, 100)]), "firma_1", CARLA)
    from cryptography import x509 as cx
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    other = services._certificate(subject=services._name("Otra raíz", "Otra"),
                                  issuer=services._name("Otra raíz", "Otra"),
                                  public_key=key.public_key(), signing_key=key, days=1, ca=True)
    (result,) = verify(out, other.public_bytes(serialization.Encoding.PEM).decode())
    assert result["intact"] and not result["trusted"]


def test_every_use_of_the_seal_is_recorded_with_who_approved(town):
    signed(town, prepare(PDF, [Mark("firma_1", 1, 72, 100)]), "firma_1", CARLA)
    (use,) = town.uses()
    assert use["approver"] == CARLA and use["body_code"] == "MUN-99001"
    assert use["document"] == "MUN-99001.X" and len(use["document_hash"]) == 64
    assert KeyUse.objects.count() == 1


def test_the_key_never_leaves_and_is_not_stored_in_the_clear(town):
    seal = Seal.objects.get()
    assert b"PRIVATE KEY" not in bytes(seal.encrypted_key)
    answer = town.seal()
    assert "PRIVATE" not in str(answer) and len(answer["chain"]) == 3


def test_the_service_refuses_an_old_approval_an_advanced_signature_and_a_stranger(town):
    arguments = dict(document_hash="a" * 64, document="d", approver=CARLA)
    old = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    with pytest.raises(SigningError) as failure:
        town.sign_raw(b"x", approved_at=old, **arguments)
    assert failure.value.code == "approval_too_old"
    with pytest.raises(SigningError) as failure:
        town._call("POST", "/signatures", {"data": "eA==", "approved_at": now(),
                                           "kind": "avanzada", **arguments})
    assert failure.value.code == "only_simple_signatures"
    stranger = SigningClient("http://testserver", "MUN-99001", generate_key(), transport=TRANSPORT)
    with pytest.raises(SigningError):
        stranger.sign_raw(b"x", approved_at=now(), **arguments)
    assert KeyUse.objects.count() == 0


def test_a_seal_is_issued_only_by_the_operator(client, settings):
    settings.SIGNING_OPERATOR_TOKEN = "operator-secret"
    body = {"body_code": "SSA-99002", "body_name": "Autoridad Sanitaria", "member_key": "x"}
    assert client.post("/seals", body, content_type="application/json").status_code == 403
    assert client.post("/seals", body, content_type="application/json",
                       HTTP_X_OPERATOR_TOKEN="operator-secret").status_code == 201
