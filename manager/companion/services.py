"""The companion's rules. No model is called from here: whatever proposes a
procedure (a person, or an AI client through the MCP connector) passes through
the same checks, and a person publishes."""
import io
import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

from django.db import transaction
from django.utils import timezone
from jsonschema import Draft202012Validator

from casefiles import services as casefiles
from core.text import Refused

from .models import LegalSource, Procedure, ProcedureVersion

FORMAT = "procedimiento-0.1-draft"


@lru_cache
def _schema() -> Draft202012Validator:
    path = Path(__file__).parent / "schemas" / "procedimiento.schema.json"
    return Draft202012Validator(json.loads(path.read_text("utf-8")))


def normalize(text: str) -> str:
    """How two texts are compared: same letters and digits, whatever the line
    breaks, spacing or typographic quotes. Accents are kept: they are letters."""
    text = unicodedata.normalize("NFC", text)
    text = text.replace("“", '"').replace("”", '"').replace("«", '"').replace("»", '"')
    text = text.replace("’", "'").replace("‘", "'")
    return re.sub(r"\s+", " ", text).strip().lower()


def quote_found(quote: str, source_text: str) -> bool:
    """Word for word (prototype D37). An ellipsis joins passages that must each
    be found, in order."""
    haystack, position = normalize(source_text), 0
    for part in re.split(r"\s*(?:\[\.\.\.\]|\(\.\.\.\)|…|\.\.\.)\s*", quote):
        part = normalize(part).strip(' "')
        if not part:
            continue
        if len(part) < 8:
            return False
        found = haystack.find(part, position)
        if found < 0:
            return False
        position = found + len(part)
    return position > 0


def _texts(body) -> dict:
    """The sources that can be quoted today: a deleted one cannot."""
    return {s.key: s.text for s in LegalSource.objects.filter(body=body, withdrawn_at=None)}


def add_source(body, actor: dict, *, key, title, citation, text, url="",
               replace=False) -> LegalSource:
    """Add a legal source. One that exists is replaced only on purpose, by the
    administrator: procedures quote it."""
    if not key or not title or not citation or len(text.strip()) < 40:
        raise Refused("bad_request")
    existing = LegalSource.objects.filter(body=body, key=key).first()
    if existing and existing.withdrawn_at is None and not replace:
        raise Refused("source_exists", 409)
    source, _ = LegalSource.objects.update_or_create(body=body, key=key, defaults={
        "title": title, "citation": citation, "text": text, "url": url, "added_by": actor,
        "withdrawn_at": None})
    return source


def withdraw_source(body, key) -> LegalSource:
    source = LegalSource.objects.filter(body=body, key=key, withdrawn_at=None).first()
    if source is None:
        raise Refused("not_found", 404)
    source.withdrawn_at = timezone.now()
    source.save(update_fields=["withdrawn_at"])
    return source


def citation_problems(body, data: dict) -> list[dict]:
    """The quotes of a procedure that cannot be found today, each with its
    place: the source is not there (never loaded, or deleted) or the passage is
    not in its text (never was, or the text was replaced)."""
    texts, found = _texts(body), []
    for section in ("pasos", "requisitos", "no_se_puede_exigir"):
        for index, item in enumerate(data.get(section) or []):
            cite = item.get("cita")
            if cite is None:
                continue
            if cite["fuente"] not in texts:
                found.append({"donde": f"{section}/{index}/cita/fuente",
                              "motivo": "fuente_desconocida"})
            elif not quote_found(cite["texto"], texts[cite["fuente"]]):
                found.append({"donde": f"{section}/{index}/cita/texto",
                              "motivo": "cita_no_encontrada"})
    return found


def cited_by(body) -> dict:
    """For each source, the procedures whose published version quotes it."""
    out = {}
    for procedure in Procedure.objects.filter(body=body):
        version = procedure.published()
        if version is None:
            continue
        for section in ("pasos", "requisitos", "no_se_puede_exigir"):
            for item in version.data.get(section) or []:
                key = (item.get("cita") or {}).get("fuente")
                if key and procedure.name not in out.setdefault(key, []):
                    out[key].append(procedure.name)
    return out


def check_citations(body, data: dict) -> tuple[dict, list[dict]]:
    """Return the procedure without the items whose quoted passage is not in
    the source it names, and the list of what was removed and why. The check is
    code, not a model's opinion."""
    texts = _texts(body)
    kept, rejected = {**data}, []

    def verify(section, item, required=True):
        cite = item.get("cita")
        if cite is None:
            return not required
        text = texts.get(cite["fuente"])
        if text is None:
            rejected.append({"seccion": section, "elemento": item.get("id") or item.get("nombre"),
                             "motivo": "fuente_desconocida", "cita": cite})
            return False
        if not quote_found(cite["texto"], text):
            rejected.append({"seccion": section, "elemento": item.get("id") or item.get("nombre"),
                             "motivo": "cita_no_encontrada", "cita": cite})
            return False
        return True

    kept["requisitos"] = [r for r in data.get("requisitos", []) if verify("requisitos", r)]
    if "no_se_puede_exigir" in data:
        kept["no_se_puede_exigir"] = [r for r in data["no_se_puede_exigir"]
                                      if verify("no_se_puede_exigir", r)]
    if "pasos" in data:
        kept["pasos"] = [p for p in data["pasos"] if verify("pasos", p, required=False)]
    return kept, rejected


def _duplicates(data: dict) -> list[tuple[str, int]]:
    """Identifiers must be unique in their list: a condition's answer and the
    checklist's rows are kept by requirement identifier."""
    out = []
    for section in ("pasos", "requisitos"):
        seen = set()
        for index, item in enumerate(data.get(section) or []):
            if isinstance(item, dict) and item.get("id") in seen:
                out.append((section, index))
            seen.add(isinstance(item, dict) and item.get("id"))
    return out


def _unknown_steps(data: dict) -> list[int]:
    """Requirements linked to a step that the procedure does not have."""
    steps = {step.get("id") for step in data.get("pasos") or [] if isinstance(step, dict)}
    return [index for index, item in enumerate(data.get("requisitos") or [])
            if isinstance(item, dict) and "paso" in item and item["paso"] not in steps]


def problems(body, data) -> list[dict]:
    """Everything that keeps a procedure from being saved whole, with the place
    of each problem, for a person who is editing it: structure first, and when
    the structure is right, the quotes that are not in their source. Nothing is
    saved and nothing is dropped here."""
    kinds = {"required": "falta", "minLength": "falta", "enum": "valor_no_permitido",
             "const": "valor_no_permitido", "additionalProperties": "campo_desconocido"}
    found = []
    for error in _schema().iter_errors(data):
        path = [str(p) for p in error.path]
        kind = kinds.get(error.validator, "invalido")
        if error.validator == "required" and isinstance(error.instance, dict):
            for name in error.validator_value:
                if name not in error.instance:
                    found.append({"donde": "/".join(path + [name]), "motivo": "falta"})
        elif error.validator == "minLength" and error.instance:
            found.append({"donde": "/".join(path), "motivo": "muy_corto"})
        else:
            found.append({"donde": "/".join(path), "motivo": kind})
    if found:
        return sorted(found, key=lambda f: f["donde"])
    found = [{"donde": f"{section}/{index}/id", "motivo": "repetido"}
             for section, index in _duplicates(data)]
    found += [{"donde": f"requisitos/{index}/paso", "motivo": "paso_desconocido"}
              for index in _unknown_steps(data)]
    found += citation_problems(body, data)
    if not data.get("requisitos"):
        found.append({"donde": "requisitos", "motivo": "falta"})
    return found


@transaction.atomic
def propose(body, actor: dict, data: dict) -> ProcedureVersion:
    """Save a procedure as a draft. Its structure is checked, and every quoted
    passage is looked for word for word in the legal source it names."""
    errors = sorted(_schema().iter_errors(data), key=lambda e: list(e.path))
    if errors:
        where = "/".join(str(p) for p in errors[0].path)
        raise Refused("procedure_invalid", 422, f"{where}: {errors[0].message}"[:400])
    if _duplicates(data):
        section, index = _duplicates(data)[0]
        raise Refused("procedure_invalid", 422, f"{section}/{index}/id: repeated")
    if _unknown_steps(data):
        raise Refused("procedure_invalid", 422,
                      f"requisitos/{_unknown_steps(data)[0]}/paso: not a step of this procedure")
    kept, rejected = check_citations(body, data)
    # a step dropped for its quote takes its links with it, not the requirements
    left = {step["id"] for step in kept.get("pasos", [])}
    kept["requisitos"] = [{k: v for k, v in r.items() if k != "paso" or v in left}
                          for r in kept["requisitos"]]
    procedure, _ = Procedure.objects.update_or_create(
        body=body, code=data["codigo"], defaults={"name": data["nombre"]})
    last = procedure.versions.order_by("-number").first()
    return ProcedureVersion.objects.create(
        procedure=procedure, number=(last.number + 1) if last else 1, data=kept,
        rejected=rejected, drafted_by=actor)


@transaction.atomic
def publish(version: ProcedureVersion, user, data: dict | None = None) -> ProcedureVersion:
    """A person of the body publishes a draft, with their corrections if any:
    an official or the administrator (companion CD9), never a machine. The
    corrected text passes the same checks, and nothing rejected is published."""
    if getattr(user, "role", "") not in ("official", "admin") \
            or user.body_id != version.procedure.body_id:
        raise Refused("forbidden", 403)
    if version.status == "published":
        raise Refused("already_published", 409)
    if data is not None:
        errors = list(_schema().iter_errors(data))
        if errors:
            raise Refused("procedure_invalid", 422, errors[0].message[:400])
        kept, rejected = check_citations(version.procedure.body, data)
        if rejected:
            raise Refused("citation_not_found", 422, json.dumps(rejected, ensure_ascii=False)[:600])
        version.data = kept
    if not version.data.get("requisitos"):
        raise Refused("procedure_without_requirements", 422)
    version.status, version.published_by, version.published_at = \
        "published", user.actor(), timezone.now()
    version.save()
    return version


def version_json(version: ProcedureVersion) -> dict:
    return {"codigo": version.procedure.code, "nombre": version.procedure.name,
            "version": version.number, "estado": version.status, "procedimiento": version.data,
            "rechazados": version.rejected,
            "citas_por_revisar": [p["donde"] for p in citation_problems(
                version.procedure.body, version.data)],
            "propuesto_por": version.drafted_by,
            "publicado_por": version.published_by,
            "publicado_en": version.published_at and version.published_at.isoformat()}


# --- What a case file fulfils and lacks --------------------------------------

def procedure_of(case_file) -> ProcedureVersion | None:
    procedure = Procedure.objects.filter(body=case_file.body, code=case_file.procedure_code).first()
    if procedure is None:
        return None
    if case_file.procedure_version:
        pinned = procedure.versions.filter(number=case_file.procedure_version,
                                           status="published").first()
        if pinned:
            return pinned
    return procedure.published()


def checklist(case_file) -> dict:
    """Computed from the published procedure and the documents' types and
    states, with no model: it works with no key (companion CD2, reading)."""
    version = procedure_of(case_file)
    if version is None:
        return {"procedimiento": None, "requisitos": []}
    answers = case_file.metadata.get("condiciones", {})
    documents = list(case_file.documents.exclude(state="retirado"))
    stale = {p["donde"].split("/")[1] for p in citation_problems(case_file.body, version.data)
             if p["donde"].startswith("requisitos/")}
    rows = []
    steps = {step["id"]: step["nombre"] for step in version.data.get("pasos", [])}
    for position, requirement in enumerate(version.data.get("requisitos", [])):
        expected = requirement["documento"]
        matching = [d for d in documents if d.type == expected["tipo"]]
        done = [d for d in matching if d.state in ("incorporado", "firmado") and not d.proposed]
        condition = requirement.get("condicion")
        if condition and answers.get(requirement["id"]) is False:
            state = "no_aplica"
        elif condition and requirement["id"] not in answers and not done:
            state = "por_confirmar"
        elif done:
            state = "cumplido"
        elif matching:
            state = "en_curso"
        else:
            state = "falta"
        rows.append({"id": requirement["id"], "nombre": requirement["nombre"],
                     "condicion": condition, "estado": state,
                     "paso": requirement.get("paso") and {
                         "id": requirement["paso"], "nombre": steps.get(requirement["paso"], "")},
                     "documento_esperado": expected, "cita": requirement["cita"],
                     "cita_vigente": str(position) not in stale,
                     "documentos": [{"uid": d.uid, "titulo": d.title, "estado": d.state}
                                    for d in matching]})
    counts = {}
    for row in rows:
        counts[row["estado"]] = counts.get(row["estado"], 0) + 1
    return {"procedimiento": {"codigo": version.procedure.code, "nombre": version.procedure.name,
                              "version": version.number},
            "resumen": counts, "requisitos": rows,
            "no_se_puede_exigir": version.data.get("no_se_puede_exigir", []),
            "vacios": version.data.get("vacios", [])}


def answer_condition(case_file, user, requirement_id: str, applies: bool):
    casefiles.require_work(user, case_file)
    case_file.metadata = {**case_file.metadata, "condiciones": {
        **case_file.metadata.get("condiciones", {}), requirement_id: bool(applies)}}
    case_file.save(update_fields=["metadata"])
    casefiles.trace(case_file, "modificar", user.actor(),
                    detail={"condicion": requirement_id, "aplica": bool(applies)})


def document_text(case_file, document, who, *, purpose, via, correlation="", actor=None) -> str:
    """The text of a PDF, for a reader that cannot look at pages. It is a read
    like any other: recorded first (invariant 3)."""
    from pypdf import PdfReader
    data = casefiles.read_document(case_file, document, who, purpose=purpose, via=via,
                                   correlation=correlation, actor=actor)
    if document.media_type != casefiles.PDF:
        return ""
    try:
        return "\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(data)).pages)
    except Exception:
        return ""
