"""The node's interface. Requests between systems are signed with the member's
key; the resident authenticates with an account of the node."""
import json
import time
from functools import wraps

import jwt
from django.conf import settings
from django.contrib.auth.hashers import check_password
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from casefile_connector import TicketError, load_private_key, verify_request  # noqa: F401
from casefile_connector.clients import PeerClient, RemoteError
from casefile_connector.tokens import SCOPES, unverified_issuer
from casefile_format.validator import validate

from . import services
from .keys import node_key, node_public_key, pseudonym
from .models import (Anchor, CaseFileRecord, ConcernLink, ExchangeRequest, Grant, Member,
                     Resident, TraceRecord)


LANGUAGES = {"es": "es-CL", "en": "en"}      # language chosen -> locale file


def language(request) -> str:
    """The language the person chose (the ``lang`` cookie, the same in every
    service of the demonstration), or the default of the installation."""
    import os
    chosen = request.COOKIES.get("lang")
    default = os.environ.get("DEFAULT_LANGUAGE", "en")
    return chosen if chosen in LANGUAGES else (default if default in LANGUAGES else "en")


def error(status, code, detail=""):
    return JsonResponse({"error": code, "detail": detail}, status=status)


def payload(request):
    try:
        return json.loads(request.body or b"{}")
    except ValueError:
        return None


def member_required(view):
    """Authenticate the calling system by its signed request."""
    @csrf_exempt
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        header = request.headers.get("Authorization", "")
        token = header[7:] if header.startswith("Bearer ") else ""
        try:
            member = Member.objects.filter(code=unverified_issuer(token), active=True).first()
            if member is None:
                return error(401, "unknown_member")
            verify_request(token, public_key=member.public_key, audience="node",
                           method=request.method, path=request.path,
                           body=request.body or None, issuer=member.code)
        except TicketError as failure:
            return error(401, failure.code, failure.detail)
        request.member = member
        return view(request, *args, **kwargs)
    return wrapper


def info(request):
    return JsonResponse({"name": settings.NODE_NAME, "public_key": node_public_key(),
                         "ticket_lifetime": settings.TICKET_LIFETIME,
                         "holds_documents": False})


@csrf_exempt
def members(request):
    if request.method == "POST":
        if not settings.NODE_OPERATOR_TOKEN or \
                request.headers.get("X-Operator-Token") != settings.NODE_OPERATOR_TOKEN:
            return error(403, "operator_only")
        data = payload(request)
        if not data or not {"code", "name", "public_key"} <= set(data):
            return error(400, "bad_request")
        member, _ = Member.objects.update_or_create(code=data["code"], defaults={
            "name": data["name"], "system_name": data.get("system", ""),
            "connector_url": data.get("connector_url", ""), "public_key": data["public_key"]})
        return JsonResponse(member.public(), status=201)
    return member_required(
        lambda r: JsonResponse({"members": [m.public() for m in Member.objects.filter(active=True)]})
    )(request)


def _record_for(member, uid, scopes=("read",)):
    """The record, if the member holds it or has a grant with these scopes."""
    record = CaseFileRecord.objects.filter(uid=uid).first()
    if record is None:
        return None, None, error(404, "not_found")
    if record.holder_id == member.id:
        return record, None, None
    grant = services.active_grant(record, member, scopes)
    if grant is None:
        return record, None, error(403, "no_grant")
    return record, grant, None


@member_required
@require_http_methods(["GET", "PUT"])
def case_file(request, uid):
    member = request.member
    if request.method == "PUT":
        data = payload(request)
        if not data or "index_hash" not in data:
            return error(400, "bad_request")
        try:
            record = services.register(member, uid, data)
        except PermissionError as failure:
            return error(403, str(failure))
        return JsonResponse({"uid": record.uid, "holder": record.holder.code,
                             "anchors": record.anchors.count()})
    record, _, failure = _record_for(member, uid)
    if failure:
        return failure
    return JsonResponse({
        "uid": record.uid, "iuie": record.iuie, "holder": record.holder.public(),
        "procedure": {"code": record.procedure_code, "name": record.procedure_name},
        "index_hash": record.index_hash, "entries": record.entries,
        "documents": [{"uid": d.uid, "hash": d.file_hash, "type": d.type, "state": d.state}
                      for d in record.documents.all()]})


@member_required
@require_http_methods(["POST"])
def grants(request, uid):
    record = get_object_or_404(CaseFileRecord, uid=uid)
    if record.holder_id != request.member.id:
        return error(403, "not_the_holder")
    data = payload(request) or {}
    grantee = Member.objects.filter(code=data.get("grantee"), active=True).first()
    scopes = data.get("scopes") or []
    if grantee is None or not scopes or not set(scopes) <= set(SCOPES) or not data.get("purpose"):
        return error(400, "bad_request")
    grant = Grant.objects.create(
        case_file=record, grantee=grantee, scopes=scopes, purpose=data["purpose"],
        procedure=data.get("procedure") or record.procedure_code,
        expires_at=parse_datetime(data["expires_at"]) if data.get("expires_at") else None)
    services.trace(case_file_uid=uid, action="grant", requesting_body=request.member.code,
                   holder_body=record.holder.code, purpose=grant.purpose, authorization=grant.pk,
                   scopes=scopes, procedure=grant.procedure, result="allowed")
    return JsonResponse(grant.public(), status=201)


@member_required
@require_http_methods(["DELETE"])
def grant_detail(request, uid, grant_id):
    grant = get_object_or_404(Grant, pk=grant_id, case_file__uid=uid)
    if grant.case_file.holder_id != request.member.id:
        return error(403, "not_the_holder")
    grant.revoked_at = timezone.now()
    grant.save(update_fields=["revoked_at"])
    services.trace(case_file_uid=uid, action="revoke", requesting_body=request.member.code,
                   holder_body=request.member.code, authorization=grant.pk, result="allowed")
    return JsonResponse(grant.public())


@member_required
@require_http_methods(["POST"])
def requests_create(request, uid):
    record = get_object_or_404(CaseFileRecord, uid=uid)
    if record.holder_id != request.member.id:
        return error(403, "not_the_holder")
    data = payload(request) or {}
    asked = Member.objects.filter(code=data.get("asked"), active=True).first()
    scopes = data.get("scopes") or ["read", "contribute"]
    if asked is None or not data.get("what") or not data.get("purpose") \
            or not set(scopes) <= set(SCOPES):
        return error(400, "bad_request")
    grant = Grant.objects.create(case_file=record, grantee=asked, scopes=scopes,
                                 purpose=data["purpose"], procedure=record.procedure_code)
    item = ExchangeRequest.objects.create(
        case_file=record, asking=request.member, asked=asked, grant=grant, what=data["what"],
        purpose=data["purpose"], official=data.get("official") or {})
    services.trace(case_file_uid=uid, action="request", requesting_body=request.member.code,
                   holder_body=record.holder.code, official=item.official, purpose=item.purpose,
                   authorization=grant.pk, scopes=scopes, procedure=record.procedure_code,
                   result="allowed")
    return JsonResponse(item.public(), status=201)


@member_required
def requests_inbox(request):
    items = ExchangeRequest.objects.filter(asked=request.member).order_by("-id")
    return JsonResponse({"requests": [item.public() for item in items]})


@member_required
def requests_outbox(request):
    items = ExchangeRequest.objects.filter(asking=request.member).order_by("-id")
    return JsonResponse({"requests": [item.public() for item in items]})


@member_required
@require_http_methods(["POST"])
def request_answer(request, request_id):
    item = get_object_or_404(ExchangeRequest, pk=request_id)
    if item.asked_id != request.member.id:
        return error(403, "not_the_asked_body")
    if item.status != "open":
        return error(409, "request_closed")
    data = payload(request) or {}
    item.status, item.answered_at = "answered", timezone.now()
    item.answer_document = data.get("document", "")
    item.save()
    services.trace(case_file_uid=item.case_file.uid, action="answer",
                   requesting_body=request.member.code, holder_body=item.case_file.holder.code,
                   authorization=item.grant_id, purpose=item.purpose, result="allowed")
    return JsonResponse(item.public())


@member_required
@require_http_methods(["POST"])
def tickets(request, uid):
    member = request.member
    data = payload(request) or {}
    scopes = data.get("scopes") or ["read"]
    official, purpose = data.get("official") or {}, data.get("purpose", "")
    record = CaseFileRecord.objects.filter(uid=uid).first()
    if record is None:
        return error(404, "not_found")

    def refuse(reason, status=403):
        # The refusal is part of the trace too.
        services.trace(case_file_uid=uid, action="ticket", requesting_body=member.code,
                       holder_body=record.holder.code, official=official, purpose=purpose,
                       scopes=scopes, procedure=record.procedure_code, result="denied",
                       reason=reason)
        return error(status, reason)

    if not set(scopes) <= {"read", "contribute", "package"}:
        return refuse("bad_scope", 400)
    if not purpose or not official.get("id") or not official.get("name"):
        return refuse("purpose_and_official_required", 400)
    grant = None
    if record.holder_id != member.id:
        grant = services.active_grant(record, member, scopes)
        if grant is None:
            return refuse("no_grant")
    ticket_id, token = services.issue_ticket(
        record=record, member_code=member.code, member_key=member.public_key, scopes=scopes,
        official=official, purpose=purpose, grant=grant.pk if grant else "",
        request=data.get("request", ""))
    # Written before the ticket leaves the node.
    services.trace(case_file_uid=uid, action="ticket", requesting_body=member.code,
                   holder_body=record.holder.code, official=official, purpose=purpose,
                   authorization=grant.pk if grant else "", ticket=ticket_id, scopes=scopes,
                   procedure=record.procedure_code, result="allowed")
    return JsonResponse({"ticket": token, "id": ticket_id, "holder": record.holder.public(),
                         "expires_in": settings.TICKET_LIFETIME}, status=201)


@member_required
def trace_view(request, uid):
    record = get_object_or_404(CaseFileRecord, uid=uid)
    if record.holder_id != request.member.id:
        return error(403, "not_the_holder")
    return JsonResponse({
        "trace": [t.public() for t in TraceRecord.objects.filter(case_file_uid=uid).order_by("n")],
        "anchors": [{"index_hash": a.index_hash, "trace_head": a.trace_head,
                     "access_head": a.access_head, "at": a.at.isoformat()}
                    for a in record.anchors.order_by("id")]})


@csrf_exempt
@require_http_methods(["POST"])
def validate_view(request):
    verdict = validate(request.body, lang=language(request))
    if "E00" in verdict.rules():
        return error(400, "not_a_package", verdict.findings[0].message)
    return JsonResponse({"ok": verdict.ok, "case_file": verdict.case_file,
                         "summary": verdict.summary,
                         "problems": [f.__dict__ for f in verdict.findings]})


# --- The resident ---------------------------------------------------------

def _resident(request):
    header = request.headers.get("Authorization", "")
    try:
        claims = jwt.decode(header[7:], node_key().public_key(), algorithms=["EdDSA"],
                            audience="resident")
    except jwt.PyJWTError:
        return None
    return Resident.objects.filter(pseudonym=claims["sub"]).first()


@csrf_exempt
@require_http_methods(["POST"])
def resident_login(request):
    data = payload(request) or {}
    resident = Resident.objects.filter(pseudonym=pseudonym(data.get("identifier", ""))).first()
    if resident is None or not check_password(data.get("password", ""), resident.password):
        return error(401, "bad_credentials")
    issued = int(time.time())
    token = jwt.encode({"iss": "node", "aud": "resident", "sub": resident.pseudonym,
                        "iat": issued, "exp": issued + 3600}, node_key(), algorithm="EdDSA")
    return JsonResponse({"token": token, "name": resident.name})


RELATIONS = ("signed_by", "for", "on_behalf_of")


def resident_case_files(request):
    resident = _resident(request)
    if resident is None:
        return error(401, "login_required")
    out = {}
    links = ConcernLink.objects.filter(pseudonym=resident.pseudonym) \
        .select_related("case_file__holder", "document")
    for link in links:
        record = link.case_file
        item = out.setdefault(record.uid, {
            "uid": record.uid, "iuie": record.iuie, "holder": record.holder.name,
            "procedure": record.procedure_name or record.procedure_code,
            "updated_at": record.updated_at.isoformat(), "relations": [], "documents": {}})
        if link.document is None:
            if link.relation not in item["relations"]:
                item["relations"].append(link.relation)
        else:
            document = item["documents"].setdefault(link.document.uid, {
                "uid": link.document.uid, "type": link.document.type,
                "state": link.document.state, "relations": []})
            document["relations"].append(link.relation)
    for item in out.values():
        item["documents"] = list(item["documents"].values())
    return JsonResponse({"case_files": list(out.values())})


def resident_accesses(request):
    resident = _resident(request)
    if resident is None:
        return error(401, "login_required")
    uids = set(ConcernLink.objects.filter(pseudonym=resident.pseudonym)
               .values_list("case_file__uid", flat=True))
    names = dict(Member.objects.values_list("code", "name"))
    records = TraceRecord.objects.filter(case_file_uid__in=uids, action="ticket").order_by("-n")
    return JsonResponse({"accesses": [{
        "case_file": r.case_file_uid, "body": names.get(r.requesting_body, r.requesting_body),
        "official": r.official.get("name", ""), "purpose": r.purpose, "scopes": r.scopes,
        "at": r.at, "result": r.result} for r in records]})


def resident_document(request, uid):
    """The resident opens a document that concerns them. The node asks the
    holder with a ticket of its own, so the read is in the holder's access
    register like any other."""
    resident = _resident(request)
    if resident is None:
        return error(401, "login_required")
    link = ConcernLink.objects.filter(pseudonym=resident.pseudonym, document__uid=uid) \
        .select_related("case_file__holder").first()
    if link is None:
        return error(404, "not_found")
    record = link.case_file
    official = {"id": resident.pseudonym[:16], "name": resident.name, "kind": "resident"}
    ticket_id, token = services.issue_ticket(
        record=record, member_code="node", member_key=node_public_key(),
        scopes=["read", "resident"], official=official, purpose="Consulta de la persona interesada")
    services.trace(case_file_uid=record.uid, action="resident", requesting_body="node",
                   holder_body=record.holder.code, official={"name": resident.name},
                   purpose="Consulta de la persona interesada", ticket=ticket_id,
                   scopes=["read", "resident"], result="allowed")
    try:
        content, metadata = PeerClient("node", node_key(), transport=PEER_TRANSPORT).document(
            record.holder.connector_url, record.holder.code, record.uid, uid, token)
    except RemoteError as failure:
        return error(502, "holder_unreachable", failure.code)
    except Exception as failure:
        return error(502, "holder_unreachable", type(failure).__name__)
    return HttpResponse(content, content_type=metadata.get("formato", "application/pdf"))


PEER_TRANSPORT = None  # replaced in tests


# --- The page a person opens -------------------------------------------------

def desk(request):
    """The resident's desk, the validator and the list of connected bodies.
    One page; everything it shows comes from this same public interface."""
    import json as _json
    from pathlib import Path
    from django.shortcuts import render
    lang = language(request)
    strings = _json.loads((Path(__file__).parent / "locale" / f"{LANGUAGES[lang]}.json").read_text("utf-8"))
    return render(request, "node/desk.html", {
        "T": strings, "LANG": lang, "LANG_TAG": LANGUAGES[lang], "DATE_TAG": {"es": "es-CL", "en": "en-GB"}[lang], "members": [m.public() for m in Member.objects.order_by("name")]})
