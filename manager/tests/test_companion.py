"""The companion: a procedure is knowledge only when every requirement quotes
its legal source word for word and a person has published it."""
import copy
import json
from pathlib import Path

import pytest

from casefiles import services as casefiles
from companion import services
from companion.models import ProcedureVersion
from core.text import Refused

from .conftest import pdf

DEMO = Path(__file__).parents[2] / "demo"
MACHINE = {"tipo": "maquina", "identificador": "conector-mcp", "nombre": "Asistente",
           "organismo": "MUN-99001"}


def sample():
    return json.loads((DEMO / "procedures/microempresa-familiar.json").read_text("utf-8"))


@pytest.fixture
def sources(town):
    for item in json.loads((DEMO / "legal/sources.json").read_text("utf-8")):
        services.add_source(town.body, town.carla.actor(), key=item["key"], title=item["title"],
                            citation=item["citation"], url=item["url"],
                            text=(DEMO / "legal" / item["file"]).read_text("utf-8"))


@pytest.fixture
def published(town, sources):
    return services.publish(services.propose(town.body, MACHINE, sample()), town.carla)


def test_quote_must_be_word_for_word():
    text = "Artículo 3.- El microempresario deberá inscribirse en un\nregistro de microempresas."
    assert services.quote_found("deberá inscribirse en un registro", text)
    assert services.quote_found("«deberá  inscribirse en un registro»", text)
    assert services.quote_found("El microempresario [...] registro de microempresas", text)
    assert not services.quote_found("deberá inscribirse en el registro", text)       # one word
    assert not services.quote_found("debera inscribirse en un registro", text)       # an accent
    assert not services.quote_found("registro de microempresas ... El microempresario", text)
    assert not services.quote_found("...", text)


def test_sample_procedure_passes_whole(town, sources):
    version = services.propose(town.body, MACHINE, sample())
    assert version.status == "draft" and version.rejected == []
    assert len(version.data["requisitos"]) == 4 and len(version.data["no_se_puede_exigir"]) == 3


def test_invented_requirement_is_removed_and_reported(town, sources):
    data = sample()
    data["requisitos"].append({
        "id": "R9", "nombre": "Certificado de residencia",
        "documento": {"tipo": "certificado", "quien_lo_aporta": "interesado"},
        "cita": {"fuente": "decreto-102-2002",
                 "texto": "deberá acompañar un certificado de residencia emitido por la junta de vecinos"}})
    data["requisitos"].append({
        "id": "R10", "nombre": "Otro", "documento": {"tipo": "x", "quien_lo_aporta": "interesado"},
        "cita": {"fuente": "ley-que-no-existe", "texto": "cualquier texto de ocho letras"}})
    version = services.propose(town.body, MACHINE, data)
    assert [r["id"] for r in version.data["requisitos"]] == ["R1", "R2", "R3", "R4"]
    assert [(r["elemento"], r["motivo"]) for r in version.rejected] == [
        ("R9", "cita_no_encontrada"), ("R10", "fuente_desconocida")]


def test_a_requirement_without_citation_is_not_a_procedure(town, sources):
    data = sample()
    del data["requisitos"][0]["cita"]
    with pytest.raises(Refused) as refusal:
        services.propose(town.body, MACHINE, data)
    assert refusal.value.code == "procedure_invalid"


def test_only_a_person_of_the_body_publishes(town, sources):
    from core.models import Body, ServiceAccount, User
    version = services.propose(town.body, MACHINE, sample())
    machine = ServiceAccount(body=town.body, name="Lector")
    other = User(username="ajena", role="official",
                 body=Body.objects.create(code="MUN-99003", name="Otra (inventada)"))
    for nobody in (machine, other):
        with pytest.raises(Refused):
            services.publish(version, nobody)
    assert ProcedureVersion.objects.get(pk=version.pk).status == "draft"
    services.publish(version, town.carla)
    assert version.published_by["identificador"] == "SIM-0000101"
    with pytest.raises(Refused) as refusal:
        services.publish(version, town.carla)
    assert refusal.value.code == "already_published"


def test_corrections_at_publication_pass_the_same_check(town, sources):
    version = services.propose(town.body, MACHINE, sample())
    edited = copy.deepcopy(version.data)
    edited["requisitos"][1]["cita"]["texto"] = "Una declaración jurada ante notario"
    with pytest.raises(Refused) as refusal:
        services.publish(version, town.carla, edited)
    assert refusal.value.code == "citation_not_found"
    edited["requisitos"][1]["cita"]["texto"] = "Una declaración jurada simple"
    edited["requisitos"][1]["nombre"] = "Declaración jurada simple del microempresario"
    assert services.publish(version, town.carla, edited).data["requisitos"][1]["nombre"].endswith(
        "microempresario")


def test_draft_does_not_drive_the_checklist(town, sources, case_file):
    services.propose(town.body, MACHINE, sample())
    assert services.checklist(case_file) == {"procedimiento": None, "requisitos": []}


def test_checklist_follows_the_documents(town, published, case_file):
    def states():
        return {r["id"]: r["estado"] for r in services.checklist(case_file)["requisitos"]}
    assert states() == {"R1": "falta", "R2": "falta", "R3": "por_confirmar", "R4": "por_confirmar"}
    casefiles.add_document(case_file, town.carla, data=pdf("Formulario"), type="formulario_inscripcion",
                           title="Formulario de inscripción", origin="presentado")
    services.answer_condition(case_file, town.carla, "R3", False)
    services.answer_condition(case_file, town.carla, "R4", True)
    assert states() == {"R1": "cumplido", "R2": "cumplido", "R3": "no_aplica", "R4": "falta"}
    report = casefiles.add_document(case_file, town.carla, data=pdf("Informe sanitario"),
                                    type="informe_sanitario", title="Informe sanitario",
                                    required_signature="simple")
    assert states()["R4"] == "en_curso"            # a draft is not yet a fulfilled requirement
    casefiles.withdraw(report, town.carla, reason="Se reemplaza")
    assert states()["R4"] == "falta"
    proposal = casefiles.add_document(case_file, town.carla, data=pdf("Informe sanitario"),
                                      type="informe_sanitario", title="Informe propuesto",
                                      proposed=True)
    assert proposal.proposed and states()["R4"] == "en_curso"   # a machine's proposal awaits a person
    summary = services.checklist(case_file)
    assert summary["resumen"] == {"cumplido": 2, "en_curso": 1, "no_aplica": 1}
    assert summary["requisitos"][0]["cita"]["articulo"] == "3 a)"


def test_condition_answers_are_traced_and_need_the_unit(town, published, case_file):
    with pytest.raises(Refused):
        services.answer_condition(case_file, town.olga, "R3", True)
    services.answer_condition(case_file, town.carla, "R3", True)
    from casefiles.models import TraceEntry
    last = TraceEntry.objects.filter(case_file=case_file).order_by("-n").first()
    assert last.entry["detalle"]["condicion"] == "R3"


def test_document_text_is_a_recorded_read(town, case_file):
    from casefiles.models import AccessEntry
    document = casefiles.add_document(
        case_file, town.carla, data=pdf("Informe", ["La panadería funciona en la casa."]),
        type="informe", title="Informe")
    before = AccessEntry.objects.filter(case_file=case_file).count()
    text = services.document_text(case_file, document, town.carla, purpose="Revisar requisitos",
                                  via="conector_mcp")
    assert "panadería funciona en la casa" in text
    assert AccessEntry.objects.filter(case_file=case_file).count() == before + 1
    with pytest.raises(Refused):
        services.document_text(case_file, document, town.olga, purpose="Curiosidad",
                               via="conector_mcp")
    assert AccessEntry.objects.filter(case_file=case_file).count() == before + 2


def test_http_interface(town, published, case_file, client):
    client.force_login(town.carla)
    listing = client.get("/api/procedures").json()["procedimientos"]
    assert listing[0]["codigo"] == "MUESTRA-MEF-001" and listing[0]["publicada"] == 1
    assert "Artículo 3" in client.get("/api/legal-sources/decreto-102-2002").json()["texto"]
    assert client.get(f"/api/case-files/{case_file.uid}/checklist").json()["resumen"]["falta"] == 2
    draft = client.post("/api/procedures", data=json.dumps(sample()),
                        content_type="application/json", headers={"X-Requested-With": "casefile"})
    assert draft.status_code == 201 and draft.json()["version"] == 2
    assert draft.json()["estado"] == "draft"
    client.force_login(town.olga)
    assert client.get(f"/api/case-files/{case_file.uid}/checklist").status_code == 403


# --- The administrator's form (companion CD9) --------------------------------

def _save(client, data, publish=False):
    return client.post("/api/admin/procedures",
                       data=json.dumps({"procedimiento": data, "publicar": publish}),
                       content_type="application/json", headers={"X-Requested-With": "casefile"})


def test_the_administrator_edits_a_procedure_as_a_new_version(town, published, client):
    from core.models import AdminLog
    client.force_login(town.admin)
    stored = client.get("/api/procedures/MUESTRA-MEF-001/versions/1").json()["procedimiento"]
    stored["requisitos"][0]["nombre"] = "Formulario de inscripción"
    stored["pasos"][0]["plazo"] = "El mismo día"
    saved = _save(client, stored)
    assert saved.status_code == 201 and saved.json()["version"] == 2
    assert saved.json()["estado"] == "draft"
    assert saved.json()["propuesto_por"]["identificador"] == "SIM-0000100"
    # the published version is not touched, and still drives the case files
    assert ProcedureVersion.objects.get(number=1).data["requisitos"][0]["nombre"] != \
        "Formulario de inscripción"
    assert town.body.procedures.get().published().number == 1
    again = _save(client, stored, publish=True)
    assert again.json()["version"] == 3 and again.json()["estado"] == "published"
    assert town.body.procedures.get().published().number == 3
    assert [e.action for e in AdminLog.objects.order_by("id")] == [
        "guardar_procedimiento", "guardar_procedimiento", "publicar_procedimiento"]


def test_the_form_gets_every_problem_with_its_place_and_nothing_is_saved(town, published, client):
    client.force_login(town.admin)
    data = sample()
    data["requisitos"][1]["cita"]["texto"] = "Una declaración jurada ante notario"
    data["requisitos"][2]["cita"]["fuente"] = "ley-que-no-existe"
    data["requisitos"][3]["id"] = "R1"
    answer = _save(client, data)
    assert answer.status_code == 422 and answer.json()["error"] == "procedure_has_problems"
    assert {(p["donde"], p["motivo"]) for p in answer.json()["problemas"]} == {
        ("requisitos/1/cita/texto", "cita_no_encontrada"),
        ("requisitos/2/cita/fuente", "fuente_desconocida"),
        ("requisitos/3/id", "repetido")}
    data = sample()
    data["nombre"] = ""
    del data["requisitos"][0]["documento"]["tipo"]
    data["requisitos"][1]["documento"]["firma"] = "notarial"
    places = {(p["donde"], p["motivo"]) for p in _save(client, data).json()["problemas"]}
    assert places == {("nombre", "falta"), ("requisitos/0/documento/tipo", "falta"),
                      ("requisitos/1/documento/firma", "valor_no_permitido")}
    assert ProcedureVersion.objects.count() == 1


def test_a_new_procedure_from_the_form_and_who_may_use_it(town, sources, client):
    client.force_login(town.carla)
    assert _save(client, sample()).status_code == 403
    client.force_login(town.admin)
    new = {"formato": "procedimiento-0.1-draft", "codigo": "MUESTRA-002", "nombre": "Otro trámite",
           "requisitos": []}
    assert _save(client, new).json()["problemas"] == [{"donde": "requisitos", "motivo": "falta"}]
    new["requisitos"] = [{k: v for k, v in sample()["requisitos"][0].items() if k != "paso"}]
    assert _save(client, new, publish=True).json()["estado"] == "published"
    source = client.post("/api/legal-sources", data=json.dumps({
        "id": "ordenanza-inventada", "titulo": "Ordenanza de ejemplo (inventada)",
        "cita": "Ordenanza 1 de 2026", "texto": "Artículo 1.- " + "Texto inventado de muestra. " * 3}),
        content_type="application/json", headers={"X-Requested-With": "casefile"})
    assert source.status_code == 201


# --- Deleting and replacing a legal source -----------------------------------

def _source(client, key, **data):
    return client.post(f"/api/admin/legal-sources/{key}", data=json.dumps(data),
                       content_type="application/json", headers={"X-Requested-With": "casefile"})


def test_a_deleted_source_cannot_be_quoted_and_what_quoted_it_is_reported(
        town, published, case_file, client):
    from core.models import AdminLog
    client.force_login(town.carla)
    assert _source(client, "dl-3063-1979", accion="eliminar").status_code == 403
    client.force_login(town.admin)
    listed = {s["id"]: s for s in client.get("/api/legal-sources").json()["fuentes"]}
    assert listed["dl-3063-1979"]["citada_por"] == ["Patente de microempresa familiar"]
    assert _source(client, "dl-3063-1979", accion="eliminar").status_code == 200
    assert "dl-3063-1979" not in {s["id"] for s in
                                  client.get("/api/legal-sources").json()["fuentes"]}
    # the stored version is not touched; its two quotes of that source are to review
    stored = client.get("/api/procedures/MUESTRA-MEF-001/versions/1").json()
    assert len(stored["procedimiento"]["no_se_puede_exigir"]) == 3
    assert stored["citas_por_revisar"] == ["no_se_puede_exigir/1/cita/fuente",
                                           "no_se_puede_exigir/2/cita/fuente"]
    assert client.get("/api/procedures").json()["procedimientos"][0]["citas_por_revisar"] == 2
    # the text is kept for whoever reads the stored version, marked as deleted
    kept = client.get("/api/legal-sources/dl-3063-1979").json()
    assert kept["eliminada"] and "Artículo 26" in kept["texto"]
    # and the procedure cannot be saved again while it quotes the deleted source
    answer = _save(client, stored["procedimiento"])
    assert {(p["donde"], p["motivo"]) for p in answer.json()["problemas"]} == {
        ("no_se_puede_exigir/1/cita/fuente", "fuente_desconocida"),
        ("no_se_puede_exigir/2/cita/fuente", "fuente_desconocida")}
    assert ProcedureVersion.objects.count() == 1
    assert AdminLog.objects.get().action == "eliminar_fuente"
    assert _source(client, "dl-3063-1979", accion="eliminar").status_code == 404


def test_a_replaced_source_says_which_quotes_are_still_in_it(town, published, case_file, client):
    client.force_login(town.admin)
    old = client.get("/api/legal-sources/decreto-102-2002").json()
    quotes = [r["cita"]["texto"] for r in sample()["requisitos"]]
    new_text = old["texto"].replace("declaración jurada simple", "declaración jurada ante notario")
    answer = _source(client, "decreto-102-2002", accion="reemplazar", titulo=old["titulo"],
                     cita=old["cita"], url=old["url"], texto=new_text, citas=quotes)
    assert answer.status_code == 200
    assert answer.json()["citas_encontradas"] == [True, False, True, True]
    assert client.get("/api/procedures/MUESTRA-MEF-001/versions/1").json()[
        "citas_por_revisar"] == ["requisitos/1/cita/texto"]
    rows = client.get(f"/api/case-files/{case_file.uid}/checklist")
    client.force_login(town.carla)
    rows = client.get(f"/api/case-files/{case_file.uid}/checklist").json()["requisitos"]
    assert [row["cita_vigente"] for row in rows] == [True, False, True, True]
    # nobody but the administrator replaces a source that exists
    again = client.post("/api/legal-sources", data=json.dumps({
        "id": "decreto-102-2002", "titulo": "Otro", "cita": "Otro", "texto": "x" * 60}),
        content_type="application/json", headers={"X-Requested-With": "casefile"})
    assert again.status_code == 409 and again.json()["error"] == "source_exists"


def test_setup_does_not_bring_back_a_deleted_source(town, sources):
    services.withdraw_source(town.body, "dl-3063-1979")
    assert "dl-3063-1979" not in services._texts(town.body)
    assert town.body.legal_sources.filter(key="dl-3063-1979").exists()   # what setup looks at


# --- A requirement may say in which step it is asked for (companion CD11) -----

def test_a_requirement_can_be_linked_to_a_step_of_the_procedure(town, sources, case_file, client):
    data = sample()
    assert [r["paso"] for r in data["requisitos"]] == ["P1", "P1", "P1", "P3"]
    version = services.publish(services.propose(town.body, MACHINE, data), town.carla)
    assert version.data["requisitos"][3]["paso"] == "P3"
    client.force_login(town.carla)
    rows = client.get(f"/api/case-files/{case_file.uid}/checklist").json()["requisitos"]
    assert rows[3]["paso"] == {"id": "P3", "nombre": "Informar y proponer la patente"}
    # the link is optional
    del data["requisitos"][0]["paso"]
    assert services.propose(town.body, MACHINE, data).data["requisitos"][0].get("paso") is None
    # and it must name a step that exists
    data["requisitos"][1]["paso"] = "P9"
    with pytest.raises(Refused) as refusal:
        services.propose(town.body, MACHINE, data)
    assert refusal.value.code == "procedure_invalid" and "requisitos/1/paso" in refusal.value.detail
    client.force_login(town.admin)
    assert _save(client, data).json()["problemas"] == [
        {"donde": "requisitos/1/paso", "motivo": "paso_desconocido"}]


def test_a_step_dropped_for_its_quote_takes_only_its_links(town, sources):
    data = sample()
    data["pasos"][0]["cita"] = {"fuente": "decreto-102-2002", "texto": "un pasaje que no existe"}
    version = services.propose(town.body, MACHINE, data)
    assert [p["id"] for p in version.data["pasos"]] == ["P2", "P3", "P4"]
    assert len(version.data["requisitos"]) == 4
    assert [r.get("paso") for r in version.data["requisitos"]] == [None, None, None, "P3"]
