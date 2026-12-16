"""The rules of the case file. Screens, the machine interface and the connector
all come through here, so a rule is written once.

Invariants enforced here: every read is recorded before the
content is returned (3); a signed document is never modified (4); a signature
says its kind and a document never mixes kinds (6).
"""
import datetime as dt
import hashlib

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.db import transaction

from casefile_format import FORMAT_VERSION, new_uid
from casefile_format.hashing import GENESIS, canonical, chain_hash, sha256_hex
from casefile_format.package import build, dump_json, dump_jsonl, read
from casefile_format.validator import validate
from casefile_signer import KIND as SIMPLE, Mark, SigningError, prepare, sign as sign_pdf, verify
from core.models import ServiceAccount, User
from core.text import Refused, language, t

from . import gateway
from .models import (AccessEntry, ActEntry, CaseFile, Concern, Document, DocumentState,
                     IndexEntry, Person, SignatureSlot, SigningRequest, TraceEntry)

PDF = "application/pdf"
ACT_TYPES = ("decreto", "resolucion", "patente")


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# --- Registers -------------------------------------------------------------

@transaction.atomic
def _append(model, case_file, entry: dict):
    """Add one entry to a chained register. It locks the last entry, so it
    opens its own transaction: a caller must not have to remember to."""
    last = model.objects.select_for_update().filter(case_file=case_file).order_by("-n").first()
    n, previous = (last.n + 1, last.hash) if last else (1, GENESIS)
    return model.objects.create(
        case_file=case_file, n=n, entry=entry, previous_hash=previous,
        hash=chain_hash({**entry, "n": n, "hash_anterior": previous}))


def trace(case_file, action, actor, *, document=None, reason="", detail=None):
    entry = {"accion": action, "actor": actor, "en": now()}
    if document is not None:
        entry["documento"] = document.uid if isinstance(document, Document) else document
    if reason:
        entry["motivo"] = reason
    if detail:
        entry["detalle"] = detail
    return _append(TraceEntry, case_file, entry)


def record_access(case_file, actor, *, purpose, via, allowed=True, document=None,
                  correlation=""):
    entry = {"actor": actor, "finalidad": purpose, "via": via, "en": now(),
             "resultado": "permitido" if allowed else "denegado"}
    if document is not None:
        entry["documento"] = document.uid if isinstance(document, Document) else document
    if correlation:
        entry["correlacion"] = correlation
    return _append(AccessEntry, case_file, entry)


def head(model, case_file) -> str:
    last = model.objects.filter(case_file=case_file).order_by("-n").first()
    return last.hash if last else GENESIS


def verify_chain(model, case_file) -> int | None:
    """Number of the first broken entry, or None when the chain holds."""
    previous = GENESIS
    for number, item in enumerate(model.objects.filter(case_file=case_file).order_by("n"), 1):
        if (item.n != number or item.previous_hash != previous
                or item.hash != chain_hash({**item.entry, "n": item.n, "hash_anterior": previous})):
            return item.n
        previous = item.hash
    return None


def check_anchors(case_file, anchors: list[dict]) -> list[str]:
    """Compare this manager's registers with the heads the node kept (D23).
    Returns the registers that no longer contain a head the node was told."""
    broken = []
    for name, model, key in (("trazabilidad", TraceEntry, "trace_head"),
                             ("accesos", AccessEntry, "access_head")):
        hashes = set(model.objects.filter(case_file=case_file).values_list("hash", flat=True))
        hashes.add(GENESIS)
        if verify_chain(model, case_file) is not None or \
                any(anchor[key] not in hashes for anchor in anchors):
            broken.append(name)
    return broken


# --- Who may work on a case file -------------------------------------------

def can_work(who, case_file) -> bool:
    if isinstance(who, User):
        return (who.role == User.OFFICIAL and who.body_id == case_file.body_id
                and who.units.filter(pk=case_file.unit_id).exists())
    if isinstance(who, ServiceAccount):
        return (who.active and who.body_id == case_file.body_id
                and who.units.filter(pk=case_file.unit_id).exists())
    return False


def require_work(who, case_file):
    if not can_work(who, case_file):
        if isinstance(who, User) and who.is_body_admin:
            raise Refused("admin_no_case_files", 403)
        raise Refused("forbidden", 403)


# --- Whom it concerns (D35) -------------------------------------------------

def _set_concerns(*, case_file=None, document=None, concern: dict | None):
    """``concern`` is {"nadie_en_particular": bool, "personas": [...]}. It must
    be answered: a blank is refused."""
    if concern is None or (not concern.get("nadie_en_particular") and not concern.get("personas")):
        raise Refused("concern_required")
    target = document or case_file
    target.nobody_in_particular = bool(concern.get("nadie_en_particular"))
    target.save(update_fields=["nobody_in_particular"])
    target.concerns.all().delete()
    if target.nobody_in_particular:
        return
    for item in concern["personas"]:
        if item.get("relacion") not in ("para", "en_representacion_de") or not item.get("identificador"):
            raise Refused("concern_required")
        person, _ = Person.objects.get_or_create(
            identifier=item["identificador"], defaults={"name": item.get("nombre", "")})
        Concern.objects.create(case_file=case_file if document is None else None,
                               document=document, person=person, relation=item["relacion"])


def concern_of(target) -> dict:
    return {"nadie_en_particular": target.nobody_in_particular,
            "personas": [c.public() for c in target.concerns.select_related("person")]}


# --- Case files and documents ----------------------------------------------

@transaction.atomic
def create_case_file(user, *, unit, procedure_code, procedure_name, subject, concern,
                     procedure_version="", metadata=None) -> CaseFile:
    if user.role != User.OFFICIAL or not user.units.filter(pk=unit.pk).exists():
        raise Refused("admin_no_case_files" if user.is_body_admin else "forbidden", 403)
    body = type(user.body).objects.select_for_update().get(pk=user.body_id)
    iuie = f"{dt.datetime.now(dt.timezone.utc).year}-{body.next_iuie:06d}"
    body.next_iuie += 1
    body.save(update_fields=["next_iuie"])
    case_file = CaseFile.objects.create(
        uid=new_uid(body.code), iuie=iuie, body=body, unit=unit,
        procedure_code=procedure_code, procedure_name=procedure_name,
        procedure_version=procedure_version, subject=subject, metadata=metadata or {},
        created_at=now(), created_by=user.actor())
    _set_concerns(case_file=case_file, concern=concern)
    trace(case_file, "crear", user.actor())
    return case_file


def _path(document: Document, digest: str) -> str:
    extension = "pdf" if document.media_type == PDF else "bin"
    return f"{document.case_file.body.code}/{document.case_file.uid}/{document.uid}/{digest}.{extension}"


def _store(document: Document, data: bytes, state: str, actor: dict):
    """Keep the bytes of this state beside the earlier ones and move the
    document, its history and its index entry to it."""
    digest = sha256_hex(data)
    path = _path(document, digest)
    if not default_storage.exists(path):
        default_storage.save(path, ContentFile(data))
    document.file.name, document.hash, document.state = path, digest, state
    document.save()
    DocumentState.objects.create(document=document, state=state, hash=digest, at=now(), actor=actor)
    IndexEntry.objects.filter(document=document).update(hash=digest)


@transaction.atomic
def add_document(case_file, who, *, data: bytes, title, type, media_type=PDF, origin="creado",
                 required_signature="ninguna", concern=None, issuer=None, issued_at=None,
                 folio="", verification_code="", interoperability=None, reserved=False,
                 actor=None, uid=None, proposed=False, received_signed=None) -> Document:
    """Incorporate a document. Its index entry is written in the same
    transaction: a document cannot exist without one (DS 10, art. 22)."""
    actor = actor or who.actor()
    if required_signature not in ("ninguna", "simple", "avanzada"):
        raise Refused("bad_request")
    document = Document(
        uid=uid or new_uid(case_file.body.code), case_file=case_file, type=type, title=title,
        issuer=issuer or case_file.body.public(), issued_at=issued_at or now(), folio=folio,
        verification_code=verification_code or hashlib.sha256(
            f"{case_file.uid}{title}{now()}".encode()).hexdigest()[:12].upper(),
        media_type=media_type, origin=origin, interoperability=interoperability,
        required_signature=required_signature, reserved=reserved, proposed=proposed,
        state="incorporado", hash="")
    document.save()
    # A document inherits whom its case file concerns unless told otherwise.
    _set_concerns(document=document, concern=concern or concern_of(case_file))
    state = "incorporado" if required_signature == "ninguna" else "borrador"
    if received_signed:
        # A document that arrives already signed by another body is a signed
        # document here too: its signatures are kept as they came.
        state = "firmado"
        document.signature_kind = received_signed["tipo"]
        document.signatures = received_signed["firmas"]
        document.final_certificate = received_signed.get("certificado_final")
    last = IndexEntry.objects.select_for_update().filter(case_file=case_file).order_by("-number").first()
    IndexEntry.objects.create(
        case_file=case_file, number=(last.number + 1) if last else 1, document=document,
        hash="", incorporated_at=now(), incorporated_by=actor)
    _store(document, data, state, actor)
    trace(case_file, "incorporar", actor, document=document,
          detail={"origen": origin} if origin != "creado" else None)
    return document


def read_document(case_file, document, who, *, purpose, via, correlation="", actor=None,
                  allowed=None) -> bytes:
    """Return the bytes of a document. **The access register is written first**
    (invariant 3); a refusal is recorded too."""
    actor = actor or who.actor()
    if not purpose:
        raise Refused("purpose_required")
    permitted = can_work(who, case_file) if allowed is None else allowed
    with transaction.atomic():
        record_access(case_file, actor, purpose=purpose, via=via, allowed=permitted,
                      document=document, correlation=correlation)
    if not permitted:
        require_work(who, case_file)
        raise Refused("forbidden", 403)
    with default_storage.open(document.file.name, "rb") as handle:
        data = handle.read()
    if sha256_hex(data) != document.hash:
        raise Refused("integrity", 500)
    return data


def _bytes(document) -> bytes:
    with default_storage.open(document.file.name, "rb") as handle:
        return handle.read()


@transaction.atomic
def replace_content(document, user, data: bytes):
    """Only a draft changes. A document in signature or signed never does."""
    require_work(user, document.case_file)
    if document.frozen:
        raise Refused("frozen", 409)
    if document.state != "borrador":
        raise Refused("not_a_draft", 409)
    _store(document, data, "borrador", user.actor())
    trace(document.case_file, "modificar", user.actor(), document=document)


# --- Signature --------------------------------------------------------------

@transaction.atomic
def put_to_signature(document, user, *, kind, slots: list[dict]) -> SigningRequest:
    """Freeze the document and fix the place of every signer's mark (D15)."""
    case_file = document.case_file
    require_work(user, case_file)
    if document.required_signature == "ninguna":
        raise Refused("no_signature_required", 409)
    if document.frozen:
        raise Refused("frozen", 409)
    if document.state != "borrador":
        raise Refused("not_a_draft", 409)
    if document.media_type != PDF:
        raise Refused("only_pdf")
    if kind not in ("simple", "avanzada"):
        raise Refused("bad_request")
    if kind != document.required_signature:
        raise Refused("signature_kind_mismatch", 409)
    if kind == "avanzada":
        raise Refused("advanced_not_connected", 501)
    if not slots:
        raise Refused("signers_required")
    signers = []
    for slot in slots:
        signer = User.objects.filter(pk=slot.get("signer"), body=case_file.body,
                                     role=User.OFFICIAL).first()
        if signer is None:
            raise Refused("signer_outside_body")
        signers.append(signer)
    marks = [Mark(f"firma_{i}", int(s.get("page", 1)), float(s["x"]), float(s["y"]),
                  float(s.get("width", 200)), float(s.get("height", 60)))
             for i, s in enumerate(slots, start=1)]
    try:
        frozen = prepare(_bytes(document), marks)
    except Exception as failure:
        raise Refused("only_pdf", detail=str(failure)[:200]) from failure
    document.signature_kind = kind
    _store(document, frozen, "en_firma", user.actor())
    request = SigningRequest.objects.create(document=document, kind=kind,
                                            frozen_hash=document.hash,
                                            created_by=user.actor(), created_at=now())
    for order, (signer, mark) in enumerate(zip(signers, marks), start=1):
        SignatureSlot.objects.create(request=request, order=order, signer=signer,
                                     field=mark.field, page=mark.page, x=mark.x, y=mark.y,
                                     width=mark.width, height=mark.height)
    trace(case_file, "poner_en_firma", user.actor(), document=document,
          detail={"tipo": kind, "firmantes": [s.full_name for s in signers]})
    return request


@transaction.atomic
def sign(document, user, *, approved_at: str):
    """The next signer signs. The key is the body's seal, kept by the signing
    service; the record of who approved is kept there and here."""
    case_file = document.case_file
    request = document.signing_requests.filter(status="open").first()
    if document.state != "en_firma" or request is None:
        raise Refused("not_in_signature", 409)
    slot = request.slots.filter(signed_at="").order_by("order").first()
    if slot is None or slot.signer_id != user.pk:
        raise Refused("not_your_turn", 403)
    before = _bytes(document)
    try:
        client = gateway.signing(case_file.body)
        signed = sign_pdf(before, field=slot.field, client=client,
                          approver={"id": user.person_id, "name": user.full_name},
                          approved_at=approved_at, document_hash=document.hash,
                          document=document.uid, body_name=case_file.body.name)
        results = verify(signed, gateway.signing_root())
    except SigningError as failure:
        raise Refused("approval_too_old" if failure.code == "approval_too_old"
                      else "signature_failed", 502, failure.code) from failure
    if len(results) != slot.order or not all(r["valid"] and r["trusted"] for r in results):
        raise Refused("signature_failed", 502)
    slot.signed_at = now()
    slot.save(update_fields=["signed_at"])
    document.signatures = [*document.signatures, {
        "orden": slot.order, "firmante": {"identificador": user.person_id, "nombre": user.full_name},
        "organismo": case_file.body.public(), "tipo": request.kind,
        "proveedor": "Servicio de firma simple del prototipo", "firmado_en": slot.signed_at,
        "sello": results[-1]["seal_fingerprint"],
        "marca": {"pagina": slot.page, "x": slot.x, "y": slot.y, "ancho": slot.width,
                  "alto": slot.height}}]
    last = not request.slots.filter(signed_at="").exists()
    if last:
        request.status = "completed"
        request.save(update_fields=["status"])
    _store(document, signed, "firmado" if last else "en_firma", user.actor())
    if last:
        # The final certificate: what was signed, by how many, from which frozen file.
        document.final_certificate = {
            "emitido_en": now(), "hash_documento_firmado": document.hash,
            "hash_en_firma": request.frozen_hash, "firmantes": request.slots.count()}
        document.save(update_fields=["final_certificate"])
        if document.type.startswith(ACT_TYPES):
            _append(ActEntry, case_file, {
                "documento": document.uid, "tipo": document.type, "numero": document.folio,
                "emitido_en": now(), "por_interoperabilidad": False})
    trace(case_file, "firmar", user.actor(), document=document,
          detail={"orden": slot.order, "tipo": request.kind})
    return document


@transaction.atomic
def withdraw(document, user, *, reason: str):
    """A document in signature is withdrawn, never edited. A signed one stays."""
    require_work(user, document.case_file)
    if document.state == "firmado":
        raise Refused("signed_cannot_be_withdrawn", 409)
    if document.state not in ("borrador", "en_firma"):
        raise Refused("not_in_signature", 409)
    if not reason.strip():
        raise Refused("reason_required")
    document.signing_requests.filter(status="open").update(status="withdrawn")
    document.state = "retirado"
    document.save(update_fields=["state"])
    DocumentState.objects.create(document=document, state="retirado", hash=document.hash,
                                 at=now(), actor=user.actor())
    trace(document.case_file, "retirar", user.actor(), document=document, reason=reason)


# --- The package: export and import -----------------------------------------

def resolve_proposal(document, user, *, accept: bool):
    """What a machine sent is a proposal until a person decides (permits P5).
    Accepted, it is a document of the case file like any other; discarded, it
    stays in the index as withdrawn, with who discarded it."""
    case_file = document.case_file
    require_work(user, case_file)
    if not document.proposed:
        raise Refused("not_a_proposal", 409)
    with transaction.atomic():
        document.proposed = False
        if not accept:
            document.state = "retirado"
            DocumentState.objects.create(document=document, state="retirado", hash=document.hash,
                                         at=now(), actor=user.actor())
        document.save(update_fields=["proposed", "state"])
        trace(case_file, "modificar" if accept else "retirar", user.actor(), document=document,
              detail={"propuesta_de_maquina": "aceptada" if accept else "descartada"})
    return document


def document_metadata(document) -> dict:
    extension = "pdf" if document.media_type == PDF else "bin"
    signature = {"requerida": document.required_signature}
    state = document.state
    if document.required_signature != "ninguna":
        signature["estado"] = state
    out = {
        "identificador": document.uid, "expediente": document.case_file.uid,
        "tipo": document.type, "titulo": document.title, "emisor": document.issuer,
        "fecha_emision": document.issued_at, "formato": document.media_type,
        "archivo": f"documentos/{document.uid}.{extension}", "hash": document.hash,
        "origen": document.origin, "firma": signature,
        "historial": [{"estado": h.state, "hash": h.hash, "en": h.at, "por": h.actor}
                      for h in document.history.all()],
        "concierne_a": concern_of(document), "reservado": document.reserved}
    if document.folio:
        out["folio"] = document.folio
    if document.verification_code:
        out["codigo_verificacion"] = document.verification_code
    if document.interoperability:
        out["interoperabilidad"] = document.interoperability
    return out


def case_file_metadata(case_file) -> dict:
    return {
        "formato": FORMAT_VERSION, "identificador": case_file.uid, "iuie": case_file.iuie,
        "organismo_titular": case_file.body.public(), "unidad": case_file.unit.name,
        "procedimiento": {"codigo": case_file.procedure_code, "nombre": case_file.procedure_name,
                          **({"version": case_file.procedure_version}
                             if case_file.procedure_version else {})},
        "materia": case_file.subject, "estado": case_file.status,
        "creado_en": case_file.created_at, "concierne_a": concern_of(case_file),
        "nivel_acceso": case_file.access_level, "metadatos": case_file.metadata}


def index_of(case_file) -> dict:
    return {"expediente": case_file.uid, "entradas": [
        {"numero": e.number, "tipo": e.kind, "documento": e.document.uid, "hash": e.hash,
         "incorporado_en": e.incorporated_at, "incorporado_por": e.incorporated_by}
        for e in case_file.index.select_related("document")]}


def index_hash(case_file) -> str:
    return sha256_hex(canonical(index_of(case_file)))


def package_files(case_file) -> dict[str, bytes]:
    files = {"expediente.json": dump_json(case_file_metadata(case_file)),
             "indice.json": dump_json(index_of(case_file))}
    for document in case_file.documents.all():
        metadata = document_metadata(document)
        files[metadata["archivo"]] = _bytes(document)
        files[f"documentos/{document.uid}.json"] = dump_json(metadata)
        if document.signatures:
            record = {"documento": document.uid, "tipo": document.signature_kind,
                      "firmas": document.signatures}
            if document.final_certificate:
                record["certificado_final"] = document.final_certificate
            files[f"firmas/{document.uid}.json"] = dump_json(record)
    for path, model in (("registros/trazabilidad.jsonl", TraceEntry),
                        ("registros/accesos.jsonl", AccessEntry),
                        ("registros/actos.jsonl", ActEntry)):
        files[path] = dump_jsonl([e.line() for e in model.objects.filter(case_file=case_file)])
    return files


@transaction.atomic
def export_package(case_file, who, *, actor=None) -> bytes:
    """The whole case file as a package the validator accepts, sealed by the
    holder. The export itself is in the trace, so it is in the package."""
    trace(case_file, "exportar", actor or who.actor())
    return build(package_files(case_file), case_file=case_file.uid,
                 holder=case_file.body.public(), generated_at=now(),
                 key=gateway.member_key(case_file.body))


@transaction.atomic
def import_package(data: bytes, user, *, unit) -> CaseFile:
    """Bring a case file in from a package: same identifiers, same index, same
    registers. Nothing is renumbered and no hash is recomputed (invariant 2)."""
    import json
    verdict = validate(data, lang=language())
    if not verdict.ok:
        raise Refused("package_invalid", 422, "; ".join(f.message for f in verdict.findings[:5]))
    files = read(data)
    meta = json.loads(files["expediente.json"])
    if CaseFile.objects.filter(uid=meta["identificador"]).exists():
        raise Refused("already_exists", 409)
    case_file = CaseFile.objects.create(
        uid=meta["identificador"], iuie=meta["iuie"], body=user.body, unit=unit,
        procedure_code=meta["procedimiento"]["codigo"],
        procedure_name=meta["procedimiento"]["nombre"],
        procedure_version=meta["procedimiento"].get("version", ""), subject=meta["materia"],
        status=meta["estado"], access_level=meta["nivel_acceso"],
        metadata={**meta.get("metadatos", {}),
                  "importado_desde": meta["organismo_titular"]},
        created_at=meta["creado_en"], created_by=user.actor())
    _set_concerns(case_file=case_file, concern=meta["concierne_a"])
    index = json.loads(files["indice.json"])
    for entry in index["entradas"]:
        info = json.loads(files[f"documentos/{entry['documento']}.json"])
        content = files[info["archivo"]]
        signatures = json.loads(files.get(f"firmas/{info['identificador']}.json", b"{}"))
        document = Document(
            uid=info["identificador"], case_file=case_file, type=info["tipo"],
            title=info["titulo"], issuer=info["emisor"], issued_at=info["fecha_emision"],
            folio=info.get("folio", ""), verification_code=info.get("codigo_verificacion", ""),
            media_type=info["formato"], hash=info["hash"], origin=info["origen"],
            interoperability=info.get("interoperabilidad"),
            required_signature=info["firma"]["requerida"],
            state=info["historial"][-1]["estado"], reserved=info.get("reservado", False),
            signature_kind=signatures.get("tipo", ""), signatures=signatures.get("firmas", []),
            final_certificate=signatures.get("certificado_final"))
        path = _path(document, info["hash"])
        if not default_storage.exists(path):
            default_storage.save(path, ContentFile(content))
        document.file.name = path
        document.save()
        _set_concerns(document=document, concern=info["concierne_a"])
        for item in info["historial"]:
            DocumentState.objects.create(document=document, state=item["estado"],
                                         hash=item["hash"], at=item["en"], actor=item["por"])
        IndexEntry.objects.create(
            case_file=case_file, number=entry["numero"], kind=entry["tipo"], document=document,
            hash=entry["hash"], incorporated_at=entry["incorporado_en"],
            incorporated_by=entry["incorporado_por"])
    for path, model in (("registros/trazabilidad.jsonl", TraceEntry),
                        ("registros/accesos.jsonl", AccessEntry),
                        ("registros/actos.jsonl", ActEntry)):
        for line in files[path].decode("utf-8").splitlines():
            item = json.loads(line)
            body = {k: v for k, v in item.items() if k not in ("n", "hash", "hash_anterior")}
            model.objects.create(case_file=case_file, n=item["n"], entry=body,
                                 previous_hash=item["hash_anterior"], hash=item["hash"])
    trace(case_file, "importar", user.actor(),
          detail={"desde": meta["organismo_titular"]["codigo"]})
    return case_file


# --- The node ---------------------------------------------------------------

def node_record(case_file) -> dict:
    """What the node is told about a case file: hashes, never content."""
    def concerns(target, signed_by=()):
        out = [{"person": c.person.identifier,
                "relation": "for" if c.relation == "para" else "on_behalf_of"}
               for c in target.concerns.select_related("person")]
        return out + [{"person": s, "relation": "signed_by"} for s in signed_by]
    return {
        "iuie": case_file.iuie, "procedure_code": case_file.procedure_code,
        "procedure_name": case_file.procedure_name, "index_hash": index_hash(case_file),
        "entries": case_file.index.count(), "trace_head": head(TraceEntry, case_file),
        "access_head": head(AccessEntry, case_file), "concerns": concerns(case_file),
        "documents": [{
            "uid": d.uid, "hash": d.hash, "type": d.type, "state": d.state,
            "concerns": concerns(d, [s["firmante"]["identificador"] for s in d.signatures])}
            for d in case_file.documents.all()]}


def sync_node(case_file):
    """Register or update the case file at the node, with the heads of the
    registers (D23)."""
    from django.utils import timezone
    gateway.node(case_file.body).register_case_file(case_file.uid, node_record(case_file))
    case_file.node_synced_at = timezone.now()
    case_file.save(update_fields=["node_synced_at"])
