"""The demonstration, end to end, over HTTP between four running services:
the manager, the node, the signing service and the second system.

Nothing here reaches into a database or imports a service's code: it does what
a person with a browser and another system would do."""
import hashlib
import io
import json
import os
import socket
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import httpx
import pytest

from casefile_connector import load_private_key
from casefile_connector.clients import NodeClient, RemoteError
from casefile_format.validator import validate
from casefile_signer import verify

ROOT = Path(__file__).resolve().parent.parent
DEMO = json.loads((ROOT / "demo/demo.json").read_text("utf-8"))
PASSWORD = DEMO["password"]
H = {"X-Requested-With": "casefile"}
ROSA = {"identificador": "SIM-0000001", "nombre": "Rosa Fuentes Inventada", "relacion": "para"}


def free_base() -> int:
    for base in range(18100, 18900, 10):
        try:
            for port in range(base, base + 4):
                with socket.socket() as probe:
                    probe.bind(("127.0.0.1", port))
            return base
        except OSError:
            continue
    raise RuntimeError("no free ports")


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    var = tmp_path_factory.mktemp("var")
    base = free_base()
    env = {**os.environ, "VAR_DIR": str(var), "DEMO_PORT_BASE": str(base), "DJANGO_DEBUG": "1",
           "DEFAULT_LANGUAGE": "es"}
    script = [sys.executable, str(ROOT / "scripts/demo.py")]
    subprocess.run([*script, "setup"], env=env, check=True, capture_output=True)
    process = subprocess.Popen([*script, "run"], env=env, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL)
    urls = {name: f"http://127.0.0.1:{base + i}"
            for i, name in enumerate(["manager", "node", "signing", "second"])}
    probes = {"manager": "/healthz", "node": "/.well-known/node.json",
              "signing": "/.well-known/signing.json", "second": "/healthz"}
    deadline = time.time() + 60
    pending = set(urls)
    while pending and time.time() < deadline:
        for name in list(pending):
            try:
                if httpx.get(urls[name] + probes[name], timeout=2).status_code == 200:
                    pending.discard(name)
            except httpx.HTTPError:
                pass
        time.sleep(0.3)
    try:
        assert not pending, f"did not start: {pending}"
        yield type("Demo", (), {**urls, "secrets": json.loads((var / "secrets.json").read_text())})
    finally:
        process.send_signal(2)
        process.wait(timeout=20)


def session(base, username):
    client = httpx.Client(base_url=base, headers=H, timeout=60)
    # The two systems are different software and log in at different paths.
    answer = client.post("/api/login", json={"username": username, "password": PASSWORD})
    if answer.status_code == 404:
        answer = client.post("/api/session", json={"username": username, "password": PASSWORD})
    assert answer.status_code == 200, answer.text
    return client


def pdf(title, line):
    sys.path.insert(0, str(ROOT / "format/samples"))
    import build_sample
    return build_sample.pdf(title, [line])


def test_the_demonstration(demo):
    carla = session(demo.manager, "carla")
    unit = carla.get("/api/session").json()["user"]["units"][0]["id"]

    # 1. An official creates a case file, adds documents, puts one to signature and signs it.
    created = carla.post("/api/case-files", json={
        "unit": unit, "procedure_code": "MUESTRA-MEF-001",
        "procedure_name": "Patente de microempresa familiar",
        "subject": "Patente de microempresa familiar para panadería en casa habitación",
        "concern": {"nadie_en_particular": False, "personas": [ROSA]}})
    assert created.status_code == 201, created.text
    uid = created.json()["uid"]
    assert uid.startswith("MUN-99001.") and created.json()["iuie"]

    def add(title, kind, **fields):
        answer = carla.post(f"/api/case-files/{uid}/documents",
                            data={"title": title, "type": kind, **fields},
                            files={"file": ("d.pdf", pdf(title, "Documento de muestra."), "application/pdf")})
        assert answer.status_code == 201, answer.text
        return answer.json()

    form = add("Formulario de inscripción y declaración jurada", "formulario", origin="presentado")
    add("Comprobante de pago de la patente", "comprobante", origin="presentado")
    report = add("Informe de la unidad de rentas", "informe", required_signature="simple")
    base = f"/api/case-files/{uid}/documents/{report['uid']}"
    me = carla.get("/api/session").json()["user"]["id"]
    frozen = carla.post(f"{base}/put-to-signature", json={
        "kind": "simple", "slots": [{"signer": me, "page": 1, "x": 72, "y": 100}]})
    assert frozen.json()["state"] == "en_firma", frozen.text
    signed = carla.post(f"{base}/sign")
    assert signed.status_code == 200 and signed.json()["state"] == "firmado", signed.text
    signed_pdf = carla.get(f"{base}/content").content
    root = httpx.get(demo.signing + "/.well-known/signing.json").json()["root_certificate"]
    (signature,) = verify(signed_pdf, root)
    assert signature["valid"] and signature["trusted"]
    assert signature["signer"] == "Carla Méndez Inventada"
    assert signature["seal"].startswith("Sello de Municipalidad de Valle Ejemplo")

    # 2. The index, with the hash of each entry, and the registers.
    detail = carla.get(f"/api/case-files/{uid}").json()
    assert [d["index_number"] for d in detail["documents"]] == [1, 2, 3]
    assert detail["documents"][2]["hash"] == hashlib.sha256(signed_pdf).hexdigest()
    registers = carla.get(f"/api/case-files/{uid}/registers").json()
    assert registers["chains"] == {"trace": True, "access": True}

    # 3. The node knows the case file by its hashes and holds no document.
    town = NodeClient(demo.node, "MUN-99001",
                      load_private_key(demo.secrets["members"]["MUN-99001"]))
    at_node = town.resolve(uid)
    assert at_node["index_hash"] == detail["index_hash"] and at_node["entries"] == 3
    assert {d["uid"]: d["hash"] for d in at_node["documents"]}[report["uid"]] == detail["documents"][2]["hash"]
    assert town.info()["holds_documents"] is False and "title" not in json.dumps(at_node)

    # 4. The municipality asks the health authority for a report (an invented step).
    health = NodeClient(demo.node, "SSA-99002",
                        load_private_key(demo.secrets["members"]["SSA-99002"]))
    with pytest.raises(RemoteError):   # before the request, the other body has no access
        health.resolve(uid)
    members = carla.get("/api/members").json()["members"]
    assert [m["code"] for m in members] == ["SSA-99002"]
    asked = carla.post(f"/api/case-files/{uid}/requests", json={
        "asked": "SSA-99002", "what": "Informe sanitario del local de elaboración de alimentos",
        "purpose": "Patente de microempresa familiar"})
    assert asked.status_code == 201, asked.text

    # 5. The other body, in a different system, finds the request and reads.
    pedro = session(demo.second, "pedro")
    (request,) = pedro.get("/api/inbox").json()["requests"]
    assert request["case_file"] == uid and request["status"] == "open"
    opened = pedro.get(f"/api/requests/{request['id']}").json()
    assert opened["case_file"]["identificador"] == uid
    assert [d["title"] for d in opened["documents"]][0].startswith("Formulario")

    # 6. It checks each document against the index, and the signature of the signed one.
    read = pedro.get(f"/api/requests/{request['id']}/documents/{form['uid']}")
    assert read.status_code == 200 and json.loads(read.headers["X-Check"])["matches_index"] is True
    check = pedro.get(f"/api/requests/{request['id']}/documents/{report['uid']}",
                      params={"check": "1"}).json()
    assert check["matches_index"] is True
    assert check["signatures"] == [{"signer": "Carla Méndez Inventada", "valid": True,
                                    "trusted": True, "kind": "simple",
                                    "seal": check["signatures"][0]["seal"]}]

    # 7. It sends back a signed report, which enters the case file as interoperability.
    answered = pedro.post(f"/api/requests/{request['id']}/answer", json={
        "title": "Informe sanitario", "text": "El local cumple las condiciones revisadas."})
    assert answered.status_code == 201, answered.text
    assert answered.json()["index_number"] == 4
    assert answered.json()["verified_by_holder"][0] == {
        "valida": True, "confiable": True, "firmante": "Pedro Rojas Inventado"}
    detail = carla.get(f"/api/case-files/{uid}").json()
    received = detail["documents"][3]
    assert received["origin"] == "interoperabilidad" and received["uid"].startswith("SSA-99002.")
    assert received["interoperability"]["organismo_origen"]["codigo"] == "SSA-99002"
    assert received["state"] == "firmado" and received["signatures"][0]["tipo"] == "simple"
    assert detail["requests"][0]["status"] == "answered"
    assert pedro.get("/api/inbox").json()["requests"][0]["status"] == "answered"
    assert town.resolve(uid)["entries"] == 4
    # The holder's access register has the other body's reads, with official and purpose.
    registers = carla.get(f"/api/case-files/{uid}/registers").json()
    from_health = [e for e in registers["access"] if e["actor"].get("organismo") == "SSA-99002"]
    assert len(from_health) >= 4 and {e["via"] for e in from_health} == {"nodo"}
    assert from_health[0]["actor"]["nombre"] == "Pedro Rojas Inventado"
    assert registers["node"]["registers_match_node"] is True
    assert {r["action"] for r in registers["node"]["trace"]} >= {"register", "request", "ticket", "answer"}

    # 8. The person the case file is for sees it, and who consulted it.
    rosa = httpx.Client(base_url=demo.node, timeout=60)
    token = rosa.post("/me/login", json={"identifier": "SIM-0000001", "password": PASSWORD}).json()["token"]
    rosa.headers["Authorization"] = f"Bearer {token}"
    (mine,) = rosa.get("/me/case-files").json()["case_files"]
    assert mine["uid"] == uid and mine["relations"] == ["for"] and len(mine["documents"]) == 4
    accesses = rosa.get("/me/accesses").json()["accesses"]
    assert accesses and all(a["body"].startswith("Autoridad Sanitaria") for a in accesses)
    assert accesses[0]["official"] == "Pedro Rojas Inventado"
    assert accesses[0]["purpose"] == "Responder la solicitud de informe"
    opened_by_rosa = rosa.get(f"/me/documents/{form['uid']}")
    assert opened_by_rosa.status_code == 200 and opened_by_rosa.content.startswith(b"%PDF")
    registers = carla.get(f"/api/case-files/{uid}/registers").json()
    assert registers["access"][-1]["actor"]["tipo"] == "interesado"
    # Someone else sees nothing.
    luis = rosa.post("/me/login", json={"identifier": "SIM-0000002", "password": PASSWORD}).json()["token"]
    assert httpx.get(demo.node + "/me/case-files",
                     headers={"Authorization": f"Bearer {luis}"}).json() == {"case_files": []}

    # 9. The case file leaves as a package that anyone can validate.
    package = carla.get(f"/api/case-files/{uid}/package").content
    verdict = validate(package)
    assert verdict.ok and verdict.case_file == uid, [f.message for f in verdict.findings]
    assert httpx.post(demo.node + "/validate", content=package).json()["ok"] is True

    # 10. A machine reads through the same interface; each read is recorded as a machine's.
    machine = httpx.Client(base_url=demo.manager, timeout=60,
                           headers={"Authorization": f"Bearer {demo.secrets['service_key']}"})
    assert [c["uid"] for c in machine.get("/api/case-files").json()["case_files"]] == [uid]
    content = machine.get(f"/api/case-files/{uid}/documents/{form['uid']}/content",
                          params={"purpose": "Revisión automática de requisitos",
                                  "correlation_id": "caso-1"})
    assert content.status_code == 200
    last = carla.get(f"/api/case-files/{uid}/registers").json()["access"][-1]
    assert (last["actor"]["tipo"], last["correlacion"]) == ("maquina", "caso-1")

    # 11. One altered byte in the package is found, and the entry is named.
    files = {i.filename: zipfile.ZipFile(io.BytesIO(package)).read(i)
             for i in zipfile.ZipFile(io.BytesIO(package)).infolist()}
    target = f"documentos/{form['uid']}.pdf"
    files[target] = files[target][:200] + bytes([files[target][200] ^ 1]) + files[target][201:]
    altered = io.BytesIO()
    with zipfile.ZipFile(altered, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    answer = httpx.post(demo.node + "/validate", content=altered.getvalue()).json()
    assert answer["ok"] is False
    assert any(p["rule"] == "E10" and form["uid"] in p["message"] for p in answer["problems"])


# --- The assistant, through the MCP connector --------------------------------

def mcp_call(url, code, calls, mode="auto"):
    """Connect as a real MCP client over HTTP and run the calls in order."""
    import anyio
    import httpx2
    from mcp import Client
    from mcp.client.streamable_http import streamable_http_client

    async def main():
        headers = {"Authorization": f"Bearer {code}"} if code else {}
        async with httpx2.AsyncClient(headers=headers, timeout=60) as http:
            async with Client(streamable_http_client(url, http_client=http), mode=mode) as client:
                tools = sorted(tool.name for tool in (await client.list_tools()).tools)
                out = []
                for name, arguments in calls:
                    result = await client.call_tool(name, arguments)
                    out.append(result.structured_content
                               or json.loads(result.content[0].text))
                return tools, out
    return anyio.run(main)


def test_the_assistant_through_the_connector(demo):
    """An official connects an assistant. It drafts a procedure from the legal
    text, sees what a case file lacks and reads a document, and every read is
    in the access register in the official's name."""
    url = demo.manager + "/mcp"
    carla, admin = session(demo.manager, "carla"), session(demo.manager, "admin")
    unit = carla.get("/api/session").json()["user"]["units"][0]["id"]

    # Without a code there is no connector, and the refusal says where to sign in.
    refused = httpx.post(url, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                         headers={"Accept": "application/json, text/event-stream"})
    assert refused.status_code == 401
    assert "resource_metadata=" in refused.headers["www-authenticate"]
    metadata = httpx.get(demo.manager + "/.well-known/oauth-protected-resource/mcp").json()
    assert metadata["resource"] == url and metadata["authorization_servers"]

    # An administrator cannot connect an assistant; an official can, and sees the code once.
    assert admin.post("/api/connector", json={"nombre": "x"}).status_code == 403
    created = carla.post("/api/connector", json={"nombre": "Asistente de Carla"})
    assert created.status_code == 201, created.text
    code = created.json()["codigo"]
    assert code.startswith("cfk_") and "codigo" not in json.dumps(
        carla.get("/api/connector").json()["conexiones"])

    case = carla.post("/api/case-files", json={
        "unit": unit, "procedure_code": "MUESTRA-MEF-001",
        "procedure_name": "Patente de microempresa familiar",
        "subject": "Patente de microempresa familiar para amasandería",
        "concern": {"nadie_en_particular": False, "personas": [ROSA]}}).json()["uid"]
    form = carla.post(f"/api/case-files/{case}/documents", data={
        "title": "Formulario de inscripción", "type": "formulario_inscripcion",
        "origin": "presentado"}, files={"file": ("f.pdf", pdf(
            "Formulario de inscripción", "La actividad se ejerce en la casa habitación."),
            "application/pdf")}).json()

    invented = {"id": "R9", "nombre": "Certificado de antecedentes",
                "documento": {"tipo": "certificado", "quien_lo_aporta": "interesado"},
                "cita": {"fuente": "decreto-102-2002",
                         "texto": "deberá acompañar un certificado de antecedentes para fines especiales"}}
    real = {"id": "R1", "nombre": "Declaración jurada simple",
            "documento": {"tipo": "formulario_inscripcion", "quien_lo_aporta": "interesado"},
            "cita": {"fuente": "decreto-102-2002", "articulo": "3 b)",
                     "texto": "Una declaración jurada simple que contenga las siguientes menciones"}}
    tools, (sources, source, schema, draft, listing, detail, text, note) = mcp_call(url, code, [
        ("list_legal_sources", {}),
        ("read_legal_source", {"source_id": "decreto-102-2002"}),
        ("procedure_format", {}),
        ("propose_procedure", {"procedure": {
            "formato": "procedimiento-0.1-draft", "codigo": "BORRADOR-MEF", "nombre": "Borrador",
            "requisitos": [real, invented]}}),
        ("list_case_files", {}),
        ("get_case_file", {"case_file_uid": case, "purpose": "Revisar qué falta"}),
        ("read_document", {"case_file_uid": case, "document_uid": form["uid"],
                           "purpose": "Comprobar la declaración jurada"}),
        ("propose_note", {"case_file_uid": case, "title": "Lo que falta",
                          "text": "Falta confirmar si la vivienda es parte de un condominio."}),
    ])
    assert "propose_procedure" in tools and "read_document" in tools
    assert {s["id"] for s in sources["fuentes"]} == {"decreto-102-2002", "dl-3063-1979"}
    assert "Artículo 3" in source["texto"] and schema["title"]
    # The invented requirement is gone, and the draft is not a procedure yet.
    assert draft["estado"] == "draft"
    assert [r["id"] for r in draft["procedimiento"]["requisitos"]] == ["R1"]
    assert draft["rechazados"][0]["motivo"] == "cita_no_encontrada"
    assert case in [c["uid"] for c in listing["expedientes"]]
    states = {r["id"]: r["estado"] for r in detail["requisitos"]["requisitos"]}
    assert states == {"R1": "cumplido", "R2": "cumplido", "R3": "por_confirmar",
                      "R4": "por_confirmar"}
    assert "casa habitación" in text["texto"]
    assert note["propuesto_por_maquina"] is True

    # Each read is in the register, in Carla's name, by way of the connector.
    access = carla.get(f"/api/case-files/{case}/registers").json()["access"]
    by_connector = [a for a in access if a["via"] == "conector_mcp"]
    assert [a["finalidad"] for a in by_connector] == ["Revisar qué falta",
                                                      "Comprobar la declaración jurada"]
    assert {a["actor"]["identificador"] for a in by_connector} == {"SIM-0000101"}

    # A person decides on the machine's note.
    accepted = carla.post(f"/api/case-files/{case}/documents/{note['uid']}/proposal/accept")
    assert accepted.status_code == 200 and accepted.json()["proposed"] is False

    # Only a person publishes the draft.
    published = carla.post("/api/procedures/BORRADOR-MEF/versions/1/publish", json={})
    assert published.status_code == 200 and published.json()["estado"] == "published"

    # The older handshake is served at the same address.
    _, (again,) = mcp_call(url, code, [("list_procedures", {})], mode="legacy")
    assert "BORRADOR-MEF" in [p["codigo"] for p in again["procedimientos"]]

    # An official of another unit connects and does not get this case file; the attempt is recorded.
    olga = session(demo.manager, "olga")
    other = olga.post("/api/connector", json={"nombre": "Asistente de Olga"}).json()["codigo"]
    _, (denied, empty) = mcp_call(url, other, [
        ("read_document", {"case_file_uid": case, "document_uid": form["uid"],
                           "purpose": "Curiosidad"}), ("list_case_files", {})])
    assert denied["error"] == "forbidden" and empty["expedientes"] == []
    last = carla.get(f"/api/case-files/{case}/registers").json()["access"][-1]
    assert (last["resultado"], last["actor"]["identificador"]) == ("denegado", "SIM-0000103")

    # The administrator cuts a connection, then switches the connector off: both stop at once.
    connection = admin.get("/api/admin/connector").json()["conexiones"]
    mine = next(c for c in connection if c["usuario"] == "olga")
    admin.post("/api/admin/connector", json={"revocar": mine["id"]})
    with pytest.raises(Exception):
        mcp_call(url, other, [("list_case_files", {})])
    admin.post("/api/admin/connector", json={"habilitado": False})
    with pytest.raises(Exception):
        mcp_call(url, code, [("list_case_files", {})])
    assert carla.post("/api/connector", json={"nombre": "otro"}).status_code == 403
    log = [e["action"] for e in admin.get("/api/admin/users").json()["log"]]
    assert "revocar_conexion" in log and "configurar_conector" in log
    admin.post("/api/admin/connector", json={"habilitado": True})
