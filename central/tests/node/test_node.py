"""The node through its public interface, called with the connector library."""
import json

import httpx
import pytest
from django.contrib.auth.hashers import make_password

from casefile_connector import generate_key, public_b64, verify_ticket, TicketError
from casefile_connector.clients import NodeClient, RemoteError
from central.wsgi import application
from node import services, views
from node.keys import node_public_key, pseudonym
from node.models import ConcernLink, DocumentRecord, Member, Resident, TraceRecord

pytestmark = pytest.mark.django_db
CASE = "MUN-99001.01JF3Z07BY79KA1307SR9X4MV3"
DOC = "MUN-99001.01JF3Z0A5K2M4P6R8T0V2X4Z6B"
OFFICIAL = {"id": "SIM-0000201", "name": "Pedro Rojas Inventado"}
TRANSPORT = httpx.WSGITransport(app=application)


def member(code, name):
    key = generate_key()
    Member.objects.create(code=code, name=name, public_key=public_b64(key),
                          connector_url=f"http://{code.lower()}.test")
    return NodeClient("http://testserver", code, key, transport=TRANSPORT)


@pytest.fixture
def town():
    return member("MUN-99001", "Municipalidad de Valle Ejemplo")


@pytest.fixture
def health():
    return member("SSA-99002", "Autoridad Sanitaria de Ejemplo")


def record(**extra):
    return {"iuie": "2026-000123", "procedure_code": "MUESTRA-MEF-001",
            "procedure_name": "Patente de microempresa familiar", "index_hash": "a" * 64,
            "entries": 1, "trace_head": "b" * 64, "access_head": "c" * 64,
            "concerns": [{"person": "SIM-0000001", "relation": "for"}],
            "documents": [{"uid": DOC, "hash": "d" * 64, "type": "formulario",
                           "state": "incorporado",
                           "concerns": [{"person": "SIM-0000001", "relation": "for"}]}],
            **extra}


def test_the_node_registers_hashes_and_holds_no_document(town):
    town.register_case_file(CASE, record())
    assert town.resolve(CASE)["documents"] == [
        {"uid": DOC, "hash": "d" * 64, "type": "formulario", "state": "incorporado"}]
    fields = {f.name for f in DocumentRecord._meta.get_fields()}
    assert not fields & {"content", "file", "data", "title"}
    assert town.info()["holds_documents"] is False


def test_the_node_never_stores_a_persons_identifier(town):
    town.register_case_file(CASE, record())
    assert set(ConcernLink.objects.values_list("pseudonym", flat=True)) == {pseudonym("SIM-0000001")}
    from django.db import connection
    with connection.cursor() as cursor:
        for table in connection.introspection.table_names():
            cursor.execute(f'SELECT * FROM "{table}"')
            assert "SIM-0000001" not in json.dumps(cursor.fetchall(), default=str)


def test_only_the_holder_updates_a_case_file(town, health):
    town.register_case_file(CASE, record())
    with pytest.raises(RemoteError) as failure:
        health.register_case_file(CASE, record(index_hash="e" * 64))
    assert failure.value.code == "not_the_holder"


def test_a_request_without_a_grant_is_refused_and_the_refusal_is_in_the_trace(town, health):
    town.register_case_file(CASE, record())
    with pytest.raises(RemoteError) as failure:
        health.ticket(CASE, official=OFFICIAL, purpose="Curiosidad")
    assert failure.value.status == 403 and failure.value.code == "no_grant"
    refused = TraceRecord.objects.get(action="ticket")
    assert (refused.result, refused.reason, refused.requesting_body) == ("denied", "no_grant", "SSA-99002")
    with pytest.raises(RemoteError):
        health.resolve(CASE)


def test_a_request_between_bodies_creates_the_grant_and_reaches_the_inbox(town, health):
    """Prototype D22."""
    town.register_case_file(CASE, record())
    asked = town.ask(CASE, asked="SSA-99002", what="Informe sanitario del local",
                     purpose="Patente de microempresa familiar", official=OFFICIAL)
    inbox = health.inbox()["requests"]
    assert [r["id"] for r in inbox] == [asked["id"]] and inbox[0]["status"] == "open"
    assert inbox[0]["asking"]["connector_url"] == "http://mun-99001.test"

    issued = health.ticket(CASE, official=OFFICIAL, purpose="Informe sanitario",
                           scopes=["read", "contribute"], request=str(asked["id"]))
    ticket = verify_ticket(issued["ticket"], node_public_key=node_public_key(),
                           holder="MUN-99001", case_file=CASE, scope="contribute")
    assert ticket.member == "SSA-99002" and ticket.official == OFFICIAL
    assert ticket.purpose == "Informe sanitario" and ticket.procedure == "MUESTRA-MEF-001"
    # The trace entry exists and names the ticket.
    assert TraceRecord.objects.get(ticket=ticket.id).result == "allowed"

    health.answer(asked["id"], document="SSA-99002.01JF3Z0E9R1T3W5Y7A9C1E3G5J")
    assert town.outbox()["requests"][0]["status"] == "answered"
    with pytest.raises(RemoteError):
        health.answer(asked["id"], document="x")


def test_a_ticket_needs_a_purpose_and_a_responsible_official(town):
    town.register_case_file(CASE, record())
    with pytest.raises(RemoteError) as failure:
        town.ticket(CASE, official={}, purpose="")
    assert failure.value.code == "purpose_and_official_required"


def test_a_withdrawn_grant_stops_new_tickets(town, health):
    town.register_case_file(CASE, record())
    grant = town.grant(CASE, grantee="SSA-99002", scopes=["read"], purpose="Informe")
    health.ticket(CASE, official=OFFICIAL, purpose="Informe")
    town.revoke(CASE, grant["id"])
    with pytest.raises(RemoteError):
        health.ticket(CASE, official=OFFICIAL, purpose="Informe")
    # A read grant never gives a ticket to contribute.
    town.grant(CASE, grantee="SSA-99002", scopes=["read"], purpose="Informe")
    with pytest.raises(RemoteError):
        health.ticket(CASE, official=OFFICIAL, purpose="Informe", scopes=["contribute"])


def test_a_ticket_for_one_holder_is_useless_at_another(town, health):
    town.register_case_file(CASE, record())
    town.grant(CASE, grantee="SSA-99002", scopes=["read"], purpose="Informe")
    issued = health.ticket(CASE, official=OFFICIAL, purpose="Informe")
    with pytest.raises(TicketError):
        verify_ticket(issued["ticket"], node_public_key=node_public_key(), holder="MUN-99003",
                      case_file=CASE, scope="read")


def test_an_unknown_or_forged_caller_is_refused(town):
    stranger = NodeClient("http://testserver", "XXX-1", generate_key(), transport=TRANSPORT)
    with pytest.raises(RemoteError) as failure:
        stranger.members()
    assert failure.value.code == "unknown_member"
    forger = NodeClient("http://testserver", "MUN-99001", generate_key(), transport=TRANSPORT)
    with pytest.raises(RemoteError) as failure:
        forger.members()
    assert failure.value.code == "request_signature_invalid"


def test_the_trace_is_chained_and_an_altered_entry_is_found(town, health):
    town.register_case_file(CASE, record())
    town.grant(CASE, grantee="SSA-99002", scopes=["read"], purpose="Informe")
    health.ticket(CASE, official=OFFICIAL, purpose="Informe")
    assert services.verify_trace() is None
    TraceRecord.objects.filter(n=2).update(purpose="Otra cosa")
    assert services.verify_trace() == 2


def test_the_heads_of_the_holders_registers_are_kept_at_every_update(town):
    """Prototype D23."""
    town.register_case_file(CASE, record())
    town.register_case_file(CASE, record(trace_head="f" * 64, entries=2))
    anchors = town.trace(CASE)["anchors"]
    assert [a["trace_head"] for a in anchors] == ["b" * 64, "f" * 64]


def test_the_resident_sees_what_concerns_them_and_who_consulted_it(town, health, client):
    town.register_case_file(CASE, record())
    town.ask(CASE, asked="SSA-99002", what="Informe", purpose="Patente", official=OFFICIAL)
    health.ticket(CASE, official=OFFICIAL, purpose="Informe sanitario")
    Resident.objects.create(pseudonym=pseudonym("SIM-0000001"), name="Rosa Fuentes Inventada",
                            password=make_password("clave-de-muestra"))
    assert client.get("/me/case-files").status_code == 401
    bad = client.post("/me/login", {"identifier": "SIM-0000001", "password": "otra"},
                      content_type="application/json")
    assert bad.status_code == 401
    token = client.post("/me/login", {"identifier": "SIM-0000001", "password": "clave-de-muestra"},
                        content_type="application/json").json()["token"]
    headers = {"HTTP_AUTHORIZATION": f"Bearer {token}"}
    mine = client.get("/me/case-files", **headers).json()["case_files"]
    assert mine[0]["uid"] == CASE and mine[0]["relations"] == ["for"]
    assert mine[0]["documents"][0]["uid"] == DOC
    accesses = client.get("/me/accesses", **headers).json()["accesses"]
    assert accesses == [{"case_file": CASE, "body": "Autoridad Sanitaria de Ejemplo",
                         "official": "Pedro Rojas Inventado", "purpose": "Informe sanitario",
                         "scopes": ["read"], "at": accesses[0]["at"], "result": "allowed"}]
    # Another person sees nothing of this.
    Resident.objects.create(pseudonym=pseudonym("SIM-0000002"), name="Otra",
                            password=make_password("x"))
    other = client.post("/me/login", {"identifier": "SIM-0000002", "password": "x"},
                        content_type="application/json").json()["token"]
    assert client.get("/me/case-files", HTTP_AUTHORIZATION=f"Bearer {other}").json() == {"case_files": []}
    assert client.get(f"/me/documents/{DOC}", HTTP_AUTHORIZATION=f"Bearer {other}").status_code == 404


def test_the_validator_is_an_operation_of_the_node(client):
    from pathlib import Path
    sample = Path(__file__).parents[3] / "format/samples/panaderia-microempresa-familiar.zip"
    answer = client.post("/validate", sample.read_bytes(), content_type="application/zip").json()
    assert answer["ok"] is True and answer["case_file"] == CASE
    assert client.post("/validate", b"not a zip", content_type="application/zip").status_code == 400
