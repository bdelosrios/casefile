"""The manager through its HTTP interface: people, a machine reader, an
administrator, and another body arriving through the connector."""
import base64
import hashlib
import json
import time

import jwt
import pytest

from casefile_connector import generate_key, public_b64, sign_request
from casefile_connector.holder import PREFIX
from casefiles import gateway, services
from casefiles.models import AccessEntry, Document, OutgoingRequest, TraceEntry
from core.models import AdminLog, ServiceAccount

from .conftest import FOR_ROSA, pdf

H = {"HTTP_X_REQUESTED_WITH": "casefile"}


def login(client, username):
    answer = client.post("/api/login", {"username": username, "password": "clave-de-muestra-1"},
                         content_type="application/json")
    assert answer.status_code == 200, answer.content
    return client


def post(client, path, data=None):
    return client.post(path, data or {}, content_type="application/json", **H)


def upload(client, uid, **fields):
    from django.core.files.uploadedfile import SimpleUploadedFile
    data = {"title": "Informe de la unidad de rentas", "type": "informe",
            "required_signature": "simple",
            "file": SimpleUploadedFile("informe.pdf", pdf(), content_type="application/pdf"), **fields}
    return client.post(f"/api/case-files/{uid}/documents", data, **H)


def test_login_is_needed_and_a_wrong_password_is_refused(client, town):
    assert client.get("/api/case-files").status_code == 401
    assert client.get("/api/session").json()["claveunica_connected"] is False
    bad = client.post("/api/login", {"username": "carla", "password": "otra"},
                      content_type="application/json")
    assert bad.status_code == 401 and bad.json()["message"] == "Usuario o contraseña incorrectos."
    assert login(client, "carla").get("/api/session").json()["user"]["name"] == town.carla.full_name


def test_the_demonstration_inside_one_body(client, town):
    """Steps 1 and 2: create, add, put to signature, sign; index and registers."""
    login(client, "carla")
    created = post(client, "/api/case-files", {
        "unit": town.rentas.pk, "procedure_code": "MUESTRA-MEF-001",
        "procedure_name": "Patente de microempresa familiar",
        "subject": "Patente para panadería", "concern": FOR_ROSA})
    assert created.status_code == 201
    uid = created.json()["uid"]
    document = upload(client, uid).json()
    assert document["state"] == "borrador" and document["node_synced"] is True
    base = f"/api/case-files/{uid}/documents/{document['uid']}"
    frozen = post(client, f"{base}/put-to-signature", {"kind": "simple", "slots": [
        {"signer": town.carla.pk, "page": 1, "x": 72, "y": 100}]}).json()
    assert frozen["state"] == "en_firma" and frozen["slots"][0]["yours"] is True
    signed = post(client, f"{base}/sign").json()
    assert signed["state"] == "firmado" and signed["signatures"][0]["tipo"] == "simple"
    assert signed["final_certificate"]["hash_documento_firmado"] == signed["hash"]

    content = client.get(f"{base}/content")
    assert content.status_code == 200 and content["X-Document-Hash"] == signed["hash"]
    assert hashlib.sha256(content.content).hexdigest() == signed["hash"]

    detail = client.get(f"/api/case-files/{uid}").json()
    assert detail["documents"][0]["index_number"] == 1 and len(detail["index_hash"]) == 64
    registers = client.get(f"/api/case-files/{uid}/registers").json()
    assert [e["accion"] for e in registers["trace"]] == ["crear", "incorporar", "poner_en_firma", "firmar"]
    assert registers["access"][0]["finalidad"] == "Tramitación del expediente"
    assert registers["chains"] == {"trace": True, "access": True}


def test_signing_needs_a_recent_authentication(client, town, case_file, settings):
    login(client, "carla")
    document = upload(client, case_file.uid).json()
    base = f"/api/case-files/{case_file.uid}/documents/{document['uid']}"
    post(client, f"{base}/put-to-signature", {"kind": "simple", "slots": [
        {"signer": town.carla.pk, "page": 1, "x": 72, "y": 100}]})
    session = client.session
    session["approved_at"] = int(time.time()) - settings.APPROVAL_MAX_AGE - 5
    session.save()
    refused = post(client, f"{base}/sign")
    assert refused.status_code == 403 and refused.json()["error"] == "approval_too_old"
    assert post(client, "/api/confirm-password", {"password": "otra"}).status_code == 401
    assert post(client, "/api/confirm-password", {"password": "clave-de-muestra-1"}).status_code == 200
    assert post(client, f"{base}/sign").json()["state"] == "firmado"


def test_a_cross_site_request_with_only_the_cookie_changes_nothing(client, town, case_file):
    login(client, "carla")
    answer = client.post(f"/api/case-files/{case_file.uid}/requests", {"asked": "SSA-99002"},
                         content_type="application/json")
    assert answer.status_code == 403


def test_another_unit_and_the_administrator_do_not_see_the_case_file(client, town, case_file):
    """Prototype D32: an administrator does not read case files by being one."""
    login(client, "carla")
    document = upload(client, case_file.uid).json()
    path = f"/api/case-files/{case_file.uid}"
    for username, code in (("olga", "forbidden"), ("admin", "admin_no_case_files")):
        other = login(type(client)(), username)
        assert other.get(path).json()["error"] == code
        refused = other.get(f"{path}/documents/{document['uid']}/content")
        assert refused.status_code == 403
        assert uid_list(other) in ([], None)
    results = [e.entry["resultado"] for e in AccessEntry.objects.filter(case_file=case_file)]
    assert results == ["denegado", "denegado"]


def uid_list(client):
    answer = client.get("/api/case-files")
    return [c["uid"] for c in answer.json()["case_files"]] if answer.status_code == 200 else None


def test_the_administrator_manages_users_and_units_and_it_is_recorded(client, town):
    login(client, "admin")
    unit = post(client, "/api/admin/units", {"name": "Tesorería"}).json()
    created = post(client, "/api/admin/users", {
        "username": "tomas", "name": "Tomás Vera Inventado", "person_id": "SIM-0000104",
        "password": "clave-de-muestra-2", "units": [unit["id"]]})
    assert created.status_code == 201 and created.json()["units"][0]["name"] == "Tesorería"
    post(client, f"/api/admin/users/{created.json()['id']}", {"active": False})
    assert [e.action for e in AdminLog.objects.order_by("id")] == [
        "crear_unidad", "crear_usuario", "modificar_usuario"]
    assert client.get("/api/admin/users").json()["log"][0]["action"] == "modificar_usuario"
    # An official cannot administer.
    assert login(type(client)(), "carla").get("/api/admin/users").status_code == 403


def machine(town, **extra):
    key = "clave-de-la-cuenta-de-servicio"
    account = ServiceAccount.objects.create(body=town.body, name="Motor de permisos (muestra)",
                                            key_hash=hashlib.sha256(key.encode()).hexdigest(), **extra)
    account.units.set([town.rentas])
    return {"HTTP_AUTHORIZATION": f"Bearer {key}"}


def test_a_machine_reads_through_the_same_interface_and_every_read_is_recorded(client, town, case_file):
    """Step 10, permits P3 and P4."""
    document = services.add_document(case_file, town.carla, data=pdf(), type="formulario",
                                     title="Formulario", origin="presentado")
    headers = machine(town)
    assert uid_list_with(client, headers) == [case_file.uid]
    path = f"/api/case-files/{case_file.uid}/documents/{document.uid}/content"
    refused = client.get(path, **headers)
    assert refused.status_code == 400 and refused.json()["error"] == "purpose_required"
    answer = client.get(path, {"purpose": "Revisión de requisitos", "correlation_id": "caso-17"}, **headers)
    assert answer.status_code == 200 and answer.content.startswith(b"%PDF")
    (entry,) = AccessEntry.objects.filter(case_file=case_file)
    assert entry.entry["actor"]["tipo"] == "maquina" and entry.entry["via"] == "interfaz"
    assert entry.entry["finalidad"] == "Revisión de requisitos" and entry.entry["correlacion"] == "caso-17"
    # A read-only account cannot write; a wrong key is nobody.
    assert upload_as(client, case_file.uid, headers).status_code == 403
    assert client.get("/api/case-files", HTTP_AUTHORIZATION="Bearer otra").status_code == 401


def uid_list_with(client, headers):
    return [c["uid"] for c in client.get("/api/case-files", **headers).json()["case_files"]]


def upload_as(client, uid, headers):
    from django.core.files.uploadedfile import SimpleUploadedFile
    return client.post(f"/api/case-files/{uid}/documents", {
        "title": "Resumen del caso", "type": "resumen",
        "file": SimpleUploadedFile("r.pdf", pdf("Resumen"), content_type="application/pdf")}, **headers)


def test_what_a_machine_writes_enters_as_a_proposal(client, town, case_file):
    """Permits P5."""
    answer = upload_as(client, case_file.uid, machine(town, can_write=True))
    assert answer.status_code == 201
    document = Document.objects.get(uid=answer.json()["uid"])
    assert document.proposed and document.origin == "maquina"


# --- Another body, through the connector ------------------------------------

NODE, HEALTH = generate_key(), generate_key()


def ticket(case_file, scopes, request_id=""):
    now = int(time.time())
    return jwt.encode({
        "iss": "node", "sub": "SSA-99002", "aud": "MUN-99001", "jti": "ticket-1", "iat": now,
        "exp": now + 300, "case_file": case_file, "scope": scopes, "cnf": public_b64(HEALTH),
        "official": {"id": "SIM-0000201", "name": "Pedro Rojas Inventado"},
        "procedure": "MUESTRA-MEF-001", "purpose": "Informe sanitario",
        "request": request_id}, NODE, algorithm="EdDSA")


def as_health(method, path, token, body=None):
    signature = sign_request(HEALTH, issuer="SSA-99002", audience="MUN-99001", method=method,
                             path=path, body=body)
    return {"HTTP_AUTHORIZATION": f"Bearer {token}", "HTTP_X_MEMBER_SIGNATURE": signature}


@pytest.fixture
def node_key(monkeypatch):
    monkeypatch.setattr(gateway, "node_public_key", lambda: public_b64(NODE))


def test_another_body_reads_with_a_ticket_and_the_read_is_in_the_access_register(
        client, town, case_file, node_key):
    """Steps 5 and 6."""
    document = services.add_document(case_file, town.carla, data=pdf(), type="formulario",
                                     title="Formulario", origin="presentado")
    path = f"{PREFIX}/{case_file.uid}"
    index = client.get(path, **as_health("GET", path, ticket(case_file.uid, ["read"])))
    assert index.status_code == 200
    assert index.json()["index"]["entradas"][0]["hash"] == document.hash
    path = f"{path}/documents/{document.uid}"
    content = client.get(path, **as_health("GET", path, ticket(case_file.uid, ["read"])))
    assert hashlib.sha256(content.content).hexdigest() == document.hash
    entries = [e.entry for e in AccessEntry.objects.filter(case_file=case_file)]
    assert [e.get("documento") for e in entries] == [None, document.uid]
    assert entries[1]["actor"] == {"tipo": "organismo", "identificador": "SIM-0000201",
                                   "nombre": "Pedro Rojas Inventado", "organismo": "SSA-99002"}
    assert entries[1]["finalidad"] == "Informe sanitario" and entries[1]["via"] == "nodo"
    # Without a ticket, or with one for another case file, nothing is returned.
    assert client.get(path).status_code == 401
    other = ticket("MUN-99001.01JF3Z07BY79KA1307SR9X4MV3", ["read"])
    assert client.get(path, **as_health("GET", path, other)).status_code in (403, 404)


def test_a_document_sent_by_another_body_is_incorporated_as_interoperability(
        client, town, case_file, node_key, services_stub):
    """Step 7 and DS 10, art. 24."""
    OutgoingRequest.objects.create(case_file=case_file, node_id=7, asked={"code": "SSA-99002"},
                                   what="Informe sanitario", purpose="Patente", created_at="x")
    report = pdf("Informe sanitario", ["El local cumple."])
    metadata = {"identificador": "SSA-99002.01JF3Z0E9R1T3W5Y7A9C1E3G5J", "tipo": "informe",
                "titulo": "Informe sanitario", "formato": "application/pdf",
                "emisor": {"codigo": "SSA-99002", "nombre": "Autoridad Sanitaria de Ejemplo"},
                "fecha_emision": "2026-12-03T12:00:00Z",
                "hash": hashlib.sha256(report).hexdigest()}
    path = f"{PREFIX}/{case_file.uid}/documents"

    def send(meta, token_scopes=("read", "contribute")):
        body = json.dumps({"metadata": meta, "content": base64.b64encode(report).decode()}).encode()
        return client.post(path, body, content_type="application/json",
                           **as_health("POST", path, ticket(case_file.uid, list(token_scopes), "7"), body))

    assert send(metadata, ("read",)).status_code == 403
    assert send({**metadata, "hash": "0" * 64}).status_code == 422
    answer = send(metadata)
    assert answer.status_code == 201 and answer.json()["numero"] == 1
    document = Document.objects.get(uid=metadata["identificador"])   # it keeps its identifier
    assert document.origin == "interoperabilidad"
    assert document.interoperability["organismo_origen"]["codigo"] == "SSA-99002"
    assert document.interoperability["solicitud"] == "7"
    assert OutgoingRequest.objects.get().status == "answered"
    assert [e.entry["accion"] for e in TraceEntry.objects.filter(case_file=case_file)][-2:] == [
        "incorporar", "responder"]
    assert services_stub.node.calls[-1] == ("register", case_file.uid)
    assert send(metadata).status_code == 422   # the same document is not incorporated twice


def test_asking_another_body_goes_through_the_node_and_is_in_the_trace(client, town, case_file,
                                                                      services_stub):
    """Prototype D22."""
    login(client, "carla")
    answer = post(client, f"/api/case-files/{case_file.uid}/requests", {
        "asked": "SSA-99002", "what": "Informe sanitario del local",
        "purpose": "Patente de microempresa familiar"})
    assert answer.status_code == 201
    kinds = [call[0] for call in services_stub.node.calls]
    assert kinds == ["register", "ask"]
    asked = services_stub.node.calls[1][2]
    assert asked["official"] == {"id": "SIM-0000101", "name": town.carla.full_name}
    assert TraceEntry.objects.filter(case_file=case_file).last().entry["accion"] == "solicitar"
    detail = client.get(f"/api/case-files/{case_file.uid}").json()
    assert detail["requests"][0]["what"] == "Informe sanitario del local"


def test_export_and_import_through_the_interface(client, town, case_file):
    from django.core.files.uploadedfile import SimpleUploadedFile
    from casefile_format.validator import validate
    login(client, "carla")
    upload(client, case_file.uid)
    package = client.get(f"/api/case-files/{case_file.uid}/package")
    assert package.status_code == 200 and validate(package.content).ok
    again = client.post("/api/import", {"unit": town.rentas.pk, "file": SimpleUploadedFile(
        "p.zip", package.content, content_type="application/zip")}, **H)
    assert again.status_code == 409 and again.json()["error"] == "already_exists"
    bad = client.post("/api/import", {"unit": town.rentas.pk, "file": SimpleUploadedFile(
        "p.zip", package.content[:-200] + b"x" * 200, content_type="application/zip")}, **H)
    assert bad.status_code == 422 and bad.json()["error"] == "package_invalid"
    assert "no es un paquete" in bad.json()["detail"]
