"""The companion in the manager's interface: legal sources, procedures in
draft and published, and what a case file fulfils and lacks."""
from casefiles.api import _case_file, api, body_json
from core.text import Refused

from . import connector, services
from .models import ConnectorConfig, ConnectorToken, LegalSource, Procedure, ProcedureVersion


@api("GET", "POST")
def sources(request):
    if request.method == "POST":
        data = body_json(request)
        if getattr(request.who, "role", "") not in ("official", "admin"):
            raise Refused("forbidden", 403)
        source = services.add_source(
            request.who.body, request.who.actor(), key=data.get("id", ""),
            title=data.get("titulo", ""), citation=data.get("cita", ""),
            text=data.get("texto", ""), url=data.get("url", ""))
        return _json(source.public(), 201)
    used = services.cited_by(request.who.body)
    return _json({"fuentes": [{**s.public(), "citada_por": used.get(s.key, [])} for s in
                              LegalSource.objects.filter(body=request.who.body,
                                                         withdrawn_at=None)]})


@api("GET")
def source(request, key):
    item = LegalSource.objects.filter(body=request.who.body, key=key).first()
    if item is None:
        raise Refused("not_found", 404)
    return _json(item.public(with_text=True))


@api("POST", admin=True)
def admin_source(request, key):
    """The administrator replaces the text of a legal source or deletes it.
    Stored versions of procedures are not touched: the ones whose quotes can no
    longer be found are reported as to review, until a person publishes a new
    version. ``citas`` are the quotes of the form being edited: the answer says
    which of them are in the new text."""
    import hashlib
    from casefiles.api import _log
    body, data = request.who.body, body_json(request)
    current = LegalSource.objects.filter(body=body, key=key, withdrawn_at=None).first()
    if current is None:
        raise Refused("not_found", 404)
    before = hashlib.sha256(current.text.encode()).hexdigest()
    if data.get("accion") == "eliminar":
        source = services.withdraw_source(body, key)
        _log(request, "eliminar_fuente", fuente=key, sha256=before)
        return _json({"fuente": source.public(), "citas_encontradas": []})
    if data.get("accion") != "reemplazar":
        raise Refused("bad_request")
    source = services.add_source(body, request.who.actor(), key=key, replace=True,
                                 title=data.get("titulo", ""), citation=data.get("cita", ""),
                                 text=data.get("texto", ""), url=data.get("url", ""))
    _log(request, "reemplazar_fuente", fuente=key, sha256_anterior=before,
         sha256=hashlib.sha256(source.text.encode()).hexdigest())
    return _json({"fuente": source.public(), "citas_encontradas": [
        services.quote_found(str(quote), source.text) for quote in data.get("citas") or []]})


@api("GET", "POST")
def procedures(request):
    if request.method == "POST":
        version = services.propose(request.who.body, request.who.actor(), body_json(request))
        return _json(services.version_json(version), 201)
    out = []
    for procedure in Procedure.objects.filter(body=request.who.body):
        published = procedure.published()
        out.append({"codigo": procedure.code, "nombre": procedure.name,
                    "publicada": published.number if published else None,
                    "citas_por_revisar": len(services.citation_problems(
                        request.who.body, published.data)) if published else 0,
                    "versiones": [{"version": v.number, "estado": v.status,
                                   "propuesto_por": v.drafted_by, "rechazados": len(v.rejected)}
                                  for v in procedure.versions.all()]})
    return _json({"procedimientos": out})


def _version(request, code, number) -> ProcedureVersion:
    version = ProcedureVersion.objects.filter(
        procedure__body=request.who.body, procedure__code=code, number=number).first()
    if version is None:
        raise Refused("not_found", 404)
    return version


@api("GET")
def procedure_version(request, code, number):
    return _json(services.version_json(_version(request, code, number)))


@api("POST")
def publish(request, code, number):
    data = body_json(request).get("procedimiento")
    version = services.publish(_version(request, code, number), request.who, data)
    if getattr(request.who, "is_body_admin", False):
        from casefiles.api import _log
        _log(request, "publicar_procedimiento", codigo=code, version=version.number)
    return _json(services.version_json(version))


@api("POST", admin=True)
def admin_procedures(request):
    """The administrator writes a procedure in the form: a new one, or a new
    version of one that exists (a saved version is never changed). Unlike a
    machine's proposal, nothing is dropped: every problem is returned with its
    place and nothing is saved until there is none."""
    from casefiles.api import _log
    body, sent = request.who.body, body_json(request)
    data = sent.get("procedimiento")
    if not isinstance(data, dict):
        raise Refused("bad_request")
    found = services.problems(body, data)
    if found:
        return _json({"error": "procedure_has_problems",
                      "message": Refused("procedure_has_problems").message,
                      "problemas": found}, 422)
    version = services.propose(body, request.who.actor(), data)
    _log(request, "guardar_procedimiento", codigo=version.procedure.code, version=version.number)
    if sent.get("publicar"):
        version = services.publish(version, request.who)
        _log(request, "publicar_procedimiento", codigo=version.procedure.code,
             version=version.number)
    return _json(services.version_json(version), 201)


@api("GET", "POST")
def checklist(request, uid):
    case_file = _case_file(request, uid)
    if request.method == "POST":
        data = body_json(request)
        services.answer_condition(case_file, request.who, str(data.get("requisito", "")),
                                  bool(data.get("aplica")))
    return _json(services.checklist(case_file))


# --- The MCP connector: who may connect an assistant (D31, D32) -------------

def _connector_state(body):
    from django.conf import settings
    return {"habilitado": connector.enabled(body),
            "direccion": settings.PUBLIC_URL.rstrip("/") + "/mcp"}


@api("GET", "POST")
def my_connector(request):
    """An official's own connection codes. The code is returned once."""
    user = request.who
    if not hasattr(user, "connector_tokens"):
        raise Refused("forbidden", 403)
    created = None
    if request.method == "POST":
        _, created = connector.create_token(user, body_json(request).get("nombre", ""))
    return _json({**_connector_state(user.body), "codigo": created,
                  "conexiones": [k.public() for k in user.connector_tokens.order_by("-id")]},
                 201 if created else 200)


@api("POST")
def revoke_my_token(request, token_id):
    token = ConnectorToken.objects.filter(pk=token_id, user=request.who).first()
    if token is None:
        raise Refused("not_found", 404)
    connector.revoke(token)
    return _json(token.public())


@api("GET", "POST", admin=True)
def admin_connector(request):
    """The administrator switches the connector on or off for the body and
    can cut any connection. Both are written to the administrator's log."""
    from casefiles.api import _log
    body = request.who.body
    if request.method == "POST":
        data = body_json(request)
        if "habilitado" in data:
            ConnectorConfig.objects.update_or_create(
                body=body, defaults={"enabled": bool(data["habilitado"])})
            _log(request, "configurar_conector", habilitado=bool(data["habilitado"]))
        if "revocar" in data:
            token = ConnectorToken.objects.filter(pk=data["revocar"], user__body=body).first()
            if token is None:
                raise Refused("not_found", 404)
            connector.revoke(token)
            _log(request, "revocar_conexion", usuario=token.user.username, conexion=token.name)
    return _json({**_connector_state(body), "conexiones": [
        k.public() for k in ConnectorToken.objects.filter(user__body=body).order_by("-id")]})


@api("POST")
def resolve_proposal(request, uid, document_uid, decision):
    from casefiles import services as casefiles
    from casefiles.api import _document, _sync, document_json
    case_file = _case_file(request, uid)
    if not hasattr(request.who, "connector_tokens"):      # a person decides, not a machine
        raise Refused("forbidden", 403)
    document = casefiles.resolve_proposal(_document(case_file, document_uid), request.who,
                                          accept=decision == "accept")
    _sync(case_file)
    return _json(document_json(document, request.who))


def _json(data, status=200):
    from django.http import JsonResponse
    return JsonResponse(data, status=status, json_dumps_params={"ensure_ascii": False})
