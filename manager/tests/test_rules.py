"""The rules of the case file, without the screens."""
import datetime as dt
import json

import pytest

from casefile_format.validator import validate
from casefile_signer import verify
from casefiles import services
from casefiles.models import AccessEntry, ActEntry, CaseFile, Document, IndexEntry, TraceEntry
from core.text import Refused

from .conftest import FOR_ROSA, pdf


def now():
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def slot(user, x=72):
    return {"signer": user.pk, "page": 1, "x": x, "y": 100, "width": 200, "height": 60}


def report(case_file, town, **extra):
    return services.add_document(case_file, town.carla, data=pdf(), type="informe",
                                 title="Informe de la unidad de rentas",
                                 required_signature="simple", **extra)


def refusal(call):
    with pytest.raises(Refused) as failure:
        call()
    return failure.value.code


def test_a_case_file_gets_both_identifiers_and_its_creation_is_in_the_trace(case_file, town):
    assert case_file.uid.startswith("MUN-99001.") and len(case_file.uid.split(".")[1]) == 26
    assert case_file.iuie.endswith("-000001")
    (entry,) = TraceEntry.objects.filter(case_file=case_file)
    assert entry.entry["accion"] == "crear" and entry.entry["actor"]["nombre"] == town.carla.full_name
    second = services.create_case_file(town.carla, unit=town.rentas, procedure_code="X",
                                       procedure_name="X", subject="Otro", concern=FOR_ROSA)
    assert second.iuie.endswith("-000002") and second.uid != case_file.uid


def test_whom_it_concerns_must_be_answered(town, case_file):
    """Prototype D35: a blank is refused; 'nobody in particular' is an answer."""
    arguments = dict(unit=town.rentas, procedure_code="X", procedure_name="X", subject="S")
    assert refusal(lambda: services.create_case_file(town.carla, concern=None, **arguments)) == "concern_required"
    assert refusal(lambda: services.create_case_file(
        town.carla, concern={"nadie_en_particular": False, "personas": []}, **arguments)) == "concern_required"
    general = services.create_case_file(
        town.carla, concern={"nadie_en_particular": True, "personas": []}, **arguments)
    assert services.concern_of(general) == {"nadie_en_particular": True, "personas": []}
    # A document inherits whom its case file concerns, and can say otherwise.
    inherited = report(case_file, town)
    assert services.concern_of(inherited)["personas"][0]["identificador"] == "SIM-0000001"
    other = report(case_file, town, concern={"nadie_en_particular": False, "personas": [
        {"identificador": "SIM-0000009", "nombre": "Luis Inventado", "relacion": "en_representacion_de"}]})
    assert services.concern_of(other)["personas"][0]["relacion"] == "en_representacion_de"


def test_a_document_cannot_exist_without_its_index_entry(case_file, town, monkeypatch):
    document = report(case_file, town)
    entry = IndexEntry.objects.get(document=document)
    assert (entry.number, entry.hash) == (1, document.hash)
    monkeypatch.setattr(services, "_store", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("disk")))
    with pytest.raises(RuntimeError):
        report(case_file, town)
    assert Document.objects.count() == 1 and IndexEntry.objects.count() == 1


def test_every_read_is_recorded_before_the_content_is_returned(case_file, town, monkeypatch):
    """Invariant 3. The test fails if the write is removed or moved after the read."""
    document = report(case_file, town)
    order = []
    real_record, real_open = services.record_access, services.default_storage.open
    monkeypatch.setattr(services, "record_access",
                        lambda *a, **k: (order.append("record"), real_record(*a, **k))[1])
    monkeypatch.setattr(services.default_storage, "open",
                        lambda *a, **k: (order.append("open"), real_open(*a, **k))[1])
    data = services.read_document(case_file, document, town.carla,
                                  purpose="Revisión de la solicitud", via="pantalla")
    assert data.startswith(b"%PDF") and order == ["record", "open"]
    (entry,) = AccessEntry.objects.filter(case_file=case_file)
    assert entry.entry["resultado"] == "permitido" and entry.entry["documento"] == document.uid
    assert entry.entry["finalidad"] == "Revisión de la solicitud"


def test_no_record_no_read(case_file, town, monkeypatch):
    document = report(case_file, town)
    opened = []
    monkeypatch.setattr(services.default_storage, "open", lambda *a, **k: opened.append(1))
    monkeypatch.setattr(services, "record_access",
                        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("register down")))
    with pytest.raises(RuntimeError):
        services.read_document(case_file, document, town.carla, purpose="x", via="pantalla")
    assert opened == []


def test_a_read_needs_a_purpose_and_a_refused_read_is_recorded(case_file, town):
    document = report(case_file, town)
    assert refusal(lambda: services.read_document(case_file, document, town.carla,
                                                  purpose="", via="pantalla")) == "purpose_required"
    # Another unit of the same body, and the administrator, are refused.
    assert refusal(lambda: services.read_document(case_file, document, town.olga,
                                                  purpose="Curiosidad", via="pantalla")) == "forbidden"
    assert refusal(lambda: services.read_document(case_file, document, town.admin,
                                                  purpose="Curiosidad", via="pantalla")) == "admin_no_case_files"
    results = [e.entry["resultado"] for e in AccessEntry.objects.filter(case_file=case_file)]
    assert results == ["denegado", "denegado"]


def test_a_tampered_file_is_not_returned(case_file, town, settings):
    document = report(case_file, town)
    (settings.MEDIA_ROOT / document.file.name).write_bytes(b"%PDF-otro")
    assert refusal(lambda: services.read_document(case_file, document, town.carla,
                                                  purpose="x", via="pantalla")) == "integrity"


def test_the_three_states_of_a_document_and_its_history(case_file, town, services_stub):
    """Prototype D25: draft, in signature, signed; the history keeps each hash."""
    document = report(case_file, town)
    draft_hash = document.hash
    services.replace_content(document, town.carla, pdf(lines=["Texto corregido."]))
    assert document.state == "borrador" and document.hash != draft_hash

    services.put_to_signature(document, town.carla, kind="simple",
                              slots=[slot(town.carla), slot(town.jorge, 320)])
    frozen_hash = document.hash
    assert document.state == "en_firma"
    assert refusal(lambda: services.replace_content(document, town.carla, pdf())) == "frozen"
    assert refusal(lambda: services.sign(document, town.jorge, approved_at=now())) == "not_your_turn"

    services.sign(document, town.carla, approved_at=now())
    assert document.state == "en_firma" and document.final_certificate is None
    services.sign(document, town.jorge, approved_at=now())
    document.refresh_from_db()
    assert document.state == "firmado"
    assert document.final_certificate["hash_documento_firmado"] == document.hash
    assert document.final_certificate["hash_en_firma"] == frozen_hash
    assert document.final_certificate["firmantes"] == 2

    # The signed file carries two valid signatures and the first survived the second.
    results = verify(services._bytes(document), services_stub.signing.root)
    assert [(r["valid"], r["trusted"], r["signer"]) for r in results] == [
        (True, True, town.carla.full_name), (True, True, town.jorge.full_name)]
    # What the signing service was told: who approved, and the hash, not the file.
    assert services_stub.signing.uses[0]["approver"] == {"id": "SIM-0000101", "name": town.carla.full_name}

    states = [h.state for h in document.history.all()]
    assert states == ["borrador", "borrador", "en_firma", "en_firma", "firmado"]
    assert IndexEntry.objects.get(document=document).hash == document.hash
    actions = [e.entry["accion"] for e in TraceEntry.objects.filter(case_file=case_file)]
    assert actions == ["crear", "incorporar", "modificar", "poner_en_firma", "firmar", "firmar"]


def test_a_signed_document_never_changes(case_file, town):
    """Invariant 4."""
    document = report(case_file, town)
    services.put_to_signature(document, town.carla, kind="simple", slots=[slot(town.carla)])
    services.sign(document, town.carla, approved_at=now())
    signed_hash = document.hash
    assert refusal(lambda: services.replace_content(document, town.carla, pdf())) == "frozen"
    assert refusal(lambda: services.withdraw(document, town.carla, reason="Error")) == "signed_cannot_be_withdrawn"
    assert refusal(lambda: services.put_to_signature(
        document, town.carla, kind="simple", slots=[slot(town.carla)])) == "frozen"
    assert refusal(lambda: services.sign(document, town.carla, approved_at=now())) == "not_in_signature"
    document.refresh_from_db()
    assert document.hash == signed_hash and document.state == "firmado"


def test_a_document_in_signature_is_withdrawn_with_a_reason_never_edited(case_file, town):
    document = report(case_file, town)
    services.put_to_signature(document, town.carla, kind="simple", slots=[slot(town.carla)])
    assert refusal(lambda: services.withdraw(document, town.carla, reason=" ")) == "reason_required"
    services.withdraw(document, town.carla, reason="Error en el texto")
    assert document.state == "retirado"
    assert refusal(lambda: services.sign(document, town.carla, approved_at=now())) == "not_in_signature"
    last = TraceEntry.objects.filter(case_file=case_file).last()
    assert last.entry["accion"] == "retirar" and last.entry["motivo"] == "Error en el texto"


def test_a_signature_says_its_kind_and_kinds_never_mix(case_file, town):
    """Invariant 6 and prototype D24: the licence requires the advanced
    signature, which is not connected, and the simple one is refused for it."""
    licence = services.add_document(case_file, town.carla, data=pdf("Patente"), type="patente",
                                    title="Patente de microempresa familiar",
                                    required_signature="avanzada")
    assert refusal(lambda: services.put_to_signature(
        licence, town.carla, kind="simple", slots=[slot(town.carla)])) == "signature_kind_mismatch"
    assert refusal(lambda: services.put_to_signature(
        licence, town.carla, kind="avanzada", slots=[slot(town.carla)])) == "advanced_not_connected"
    assert licence.state == "borrador"
    simple = report(case_file, town)
    assert refusal(lambda: services.put_to_signature(
        simple, town.carla, kind="avanzada", slots=[slot(town.carla)])) == "signature_kind_mismatch"
    services.put_to_signature(simple, town.carla, kind="simple", slots=[slot(town.carla)])
    services.sign(simple, town.carla, approved_at=now())
    assert {s["tipo"] for s in simple.signatures} == {"simple"} and simple.signature_kind == "simple"
    plain = services.add_document(case_file, town.carla, data=pdf(), type="formulario",
                                  title="Formulario", origin="presentado")
    assert refusal(lambda: services.put_to_signature(
        plain, town.carla, kind="simple", slots=[slot(town.carla)])) == "no_signature_required"


def test_only_people_of_the_body_sign_and_a_failed_signature_changes_nothing(case_file, town, services_stub):
    from core.models import Body, User
    other = Body.objects.create(code="MUN-99003", name="Otra municipalidad")
    outsider = User.objects.create_user(username="x", password="clave-de-muestra-1", body=other,
                                        full_name="Externo", person_id="SIM-9")
    document = report(case_file, town)
    assert refusal(lambda: services.put_to_signature(
        document, town.carla, kind="simple", slots=[slot(outsider)])) == "signer_outside_body"
    services.put_to_signature(document, town.carla, kind="simple", slots=[slot(town.carla)])
    frozen = document.hash
    services_stub.signing.fail = "approval_too_old"
    assert refusal(lambda: services.sign(document, town.carla, approved_at=now())) == "approval_too_old"
    document.refresh_from_db()
    assert (document.state, document.hash, document.signatures) == ("en_firma", frozen, [])


def test_the_registers_are_chained_and_a_rewrite_is_found_against_the_node(case_file, town):
    """Prototype D23."""
    document = report(case_file, town)
    services.read_document(case_file, document, town.carla, purpose="Revisión", via="pantalla")
    anchors = [{"trace_head": services.head(TraceEntry, case_file),
                "access_head": services.head(AccessEntry, case_file)}]
    assert services.verify_chain(TraceEntry, case_file) is None
    assert services.check_anchors(case_file, anchors) == []
    # Someone with the database rewrites the access register consistently…
    AccessEntry.objects.filter(case_file=case_file).delete()
    services.record_access(case_file, town.carla.actor(), purpose="Otra cosa", via="pantalla",
                           document=document)
    assert services.verify_chain(AccessEntry, case_file) is None   # …the chain alone looks fine
    assert services.check_anchors(case_file, anchors) == ["accesos"]  # …the node's copy says no
    entry = TraceEntry.objects.filter(case_file=case_file).first()
    entry.entry = {**entry.entry, "accion": "eliminar"}
    entry.save()
    assert services.verify_chain(TraceEntry, case_file) == 1


def signed_case(case_file, town):
    services.add_document(case_file, town.carla, data=pdf("Formulario"), type="formulario",
                          title="Formulario de inscripción", origin="presentado",
                          actor={"tipo": "interesado", "identificador": "SIM-0000001",
                                 "nombre": "Rosa Fuentes Inventada"})
    document = report(case_file, town)
    services.put_to_signature(document, town.carla, kind="simple", slots=[slot(town.carla)])
    services.sign(document, town.carla, approved_at=now())
    services.read_document(case_file, document, town.carla, purpose="Revisión", via="pantalla")
    draft = report(case_file, town)
    services.put_to_signature(draft, town.carla, kind="simple", slots=[slot(town.carla)])
    services.withdraw(draft, town.carla, reason="Duplicado")
    return document


def test_an_exported_case_file_is_a_package_the_validator_accepts(case_file, town):
    signed_case(case_file, town)
    package = services.export_package(case_file, town.carla)
    verdict = validate(package)
    assert verdict.ok, [f.message for f in verdict.findings]
    assert verdict.case_file == case_file.uid


def test_a_case_file_keeps_its_identity_when_it_changes_system(case_file, town):
    """Invariant 2 and step 9: imported into another body's manager, the
    identifiers, the index and the registers are the same."""
    from core.models import Body, Unit, User
    document = signed_case(case_file, town)
    package = services.export_package(case_file, town.carla)
    before = services.package_files(case_file)
    uid, iuie = case_file.uid, case_file.iuie
    # Empty the manager, as a different installation would be.
    for model in (TraceEntry, AccessEntry, ActEntry, IndexEntry):
        model.objects.all().delete()
    Document.objects.all().delete()
    CaseFile.objects.all().delete()
    other = Body.objects.create(code="MUN-99003", name="Otra municipalidad (inventada)")
    unit = Unit.objects.create(body=other, name="Rentas")
    eva = User.objects.create_user(username="eva", password="clave-de-muestra-1", body=other,
                                   full_name="Eva Lagos Inventada", person_id="SIM-0000301")
    eva.units.set([unit])

    imported = services.import_package(package, eva, unit=unit)
    assert (imported.uid, imported.iuie) == (uid, iuie)
    after = services.package_files(imported)
    assert after["indice.json"] == before["indice.json"]
    for name in ("registros/accesos.jsonl", "registros/actos.jsonl"):
        assert after[name] == before[name]
    # The trace is the same, plus the entry of the import itself.
    old, new = before["registros/trazabilidad.jsonl"].splitlines(), after["registros/trazabilidad.jsonl"].splitlines()
    assert new[:len(old)] == old and json.loads(new[-1])["accion"] == "importar"
    assert services.verify_chain(TraceEntry, imported) is None
    assert Document.objects.get(uid=document.uid).hash == document.hash
    assert services.concern_of(imported)["personas"][0]["identificador"] == "SIM-0000001"
    # It can be exported again from the new holder and still conforms.
    assert validate(services.export_package(imported, eva)).ok
    assert refusal(lambda: services.import_package(package, eva, unit=unit)) == "already_exists"


def test_a_broken_package_is_not_imported(case_file, town):
    signed_case(case_file, town)
    package = bytearray(services.export_package(case_file, town.carla))
    package[len(package) // 2] ^= 1
    CaseFile.objects.exclude(pk=case_file.pk).delete()
    with pytest.raises(Exception):
        services.import_package(bytes(package), town.carla, unit=town.rentas)
    assert CaseFile.objects.count() == 1


def test_the_node_is_told_hashes_and_whom_it_concerns_never_content(case_file, town, services_stub):
    document = signed_case(case_file, town)
    services.sync_node(case_file)
    record = services_stub.node.records[case_file.uid]
    assert record["index_hash"] == services.index_hash(case_file) and record["entries"] == 3
    assert record["trace_head"] == services.head(TraceEntry, case_file)
    told = json.dumps(record)
    assert "Informe" not in told and "%PDF" not in told and "titulo" not in told
    signed = next(d for d in record["documents"] if d["uid"] == document.uid)
    assert {"person": "SIM-0000101", "relation": "signed_by"} in signed["concerns"]
    assert {"person": "SIM-0000001", "relation": "for"} in signed["concerns"]


def test_a_case_file_with_a_withdrawn_document_still_exports_a_valid_package(case_file, town):
    """Planned test T3: the format knows the state of a withdrawn document."""
    from casefile_format.validator import validate
    document = report(case_file, town)
    services.put_to_signature(document, town.carla, kind="simple", slots=[slot(town.carla)])
    services.withdraw(document, town.carla, reason="Error en el texto")
    verdict = validate(services.export_package(case_file, town.carla))
    assert verdict.ok, [finding.message for finding in verdict.findings]


@pytest.mark.django_db(transaction=True)
def test_a_register_entry_opens_its_own_transaction(case_file, town, monkeypatch):
    """Planned test T14: on PostgreSQL the lock of the last entry fails outside
    a transaction; SQLite does not say so. Called bare, the write must be inside one."""
    from django.db import connection
    seen = []
    real = services.chain_hash
    monkeypatch.setattr(services, "chain_hash", lambda entry: seen.append(connection.in_atomic_block) or real(entry))
    assert not connection.in_atomic_block
    services.record_access(case_file, town.carla.actor(), purpose="Prueba", via="pantalla")
    services.trace(case_file, "modificar", town.carla.actor())
    assert seen == [True, True]
