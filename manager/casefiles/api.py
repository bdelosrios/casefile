"""The manager's own interface. Everything the screens do is here, and a
machine reader uses the same operations with a service account (permits P3)."""
import hashlib
import json
import time
from functools import wraps

from django.contrib.auth import authenticate, login, logout
from django.http import HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt

from core.models import AdminLog, ServiceAccount, Unit, User
from core.text import Refused, t

from . import exchange, gateway, services
from .models import AccessEntry, ActEntry, CaseFile, Document, TraceEntry


def api(*methods, auth=True, admin=False):
    """Wrap a view: authenticate a person (session) or a machine (key), turn a
    refusal into its Spanish message, and keep cross-site requests out."""
    def decorate(view):
        @csrf_exempt
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            try:
                if request.method not in methods:
                    raise Refused("bad_request", 405)
                request.who = _who(request)
                if auth and request.who is None:
                    raise Refused("login_required", 401)
                if admin and not getattr(request.who, "is_body_admin", False):
                    raise Refused("admin_only", 403)
                return view(request, *args, **kwargs)
            except Refused as refusal:
                return JsonResponse({"error": refusal.code, "message": refusal.message,
                                     "detail": refusal.detail}, status=refusal.status)
        return wrapper
    return decorate


def _who(request):
    header = request.headers.get("Authorization", "")
    if header.startswith("Bearer "):
        digest = hashlib.sha256(header[7:].encode()).hexdigest()
        account = ServiceAccount.objects.filter(key_hash=digest, active=True).first()
        if account is None:
            raise Refused("service_key_invalid", 401)
        return account
    if not request.user.is_authenticated:
        return None
    # A session cookie alone is not enough to change something: the screens
    # send this header, which another site cannot add without permission.
    if request.method not in ("GET", "HEAD") and request.headers.get("X-Requested-With") != "casefile":
        raise Refused("forbidden", 403)
    return request.user


def body_json(request) -> dict:
    try:
        return json.loads(request.body or b"{}")
    except ValueError as failure:
        raise Refused("bad_request") from failure


def _via(who) -> str:
    return "interfaz" if isinstance(who, ServiceAccount) else "pantalla"


def _case_file(request, uid, *, work=True) -> CaseFile:
    case_file = CaseFile.objects.filter(uid=uid, body=request.who.body).first()
    if case_file is None:
        raise Refused("not_found", 404)
    if work:
        services.require_work(request.who, case_file)
    return case_file


def _document(case_file, uid) -> Document:
    document = case_file.documents.filter(uid=uid).first()
    if document is None:
        raise Refused("not_found", 404)
    return document


def _sync(case_file) -> bool:
    try:
        services.sync_node(case_file)
        return True
    except Exception:
        return False


# --- Session ----------------------------------------------------------------

def user_json(user):
    return {"id": user.pk, "username": user.username, "name": user.full_name,
            "role": user.role, "body": user.body.public(),
            "units": [{"id": u.pk, "name": u.name} for u in user.units.all()]}


@api("GET", auth=False)
def session(request):
    if request.who is None:
        return JsonResponse({"user": None, "logins": ["propio", "claveunica"],
                             "claveunica_connected": False, "links": _links()})
    return JsonResponse({"user": user_json(request.who), "links": _links(),
                         "can_sign_until": request.session.get("approved_at", 0)
                         + _approval_age()})


def _links():
    from django.conf import settings
    return settings.PUBLIC_LINKS


def app(request, path=""):
    """The screens: one page, built by project/web. Everything else it needs
    comes from this interface."""
    from django.conf import settings
    index = settings.BASE_DIR / "static" / "app" / "index.html"
    if not index.exists():
        return HttpResponse(t("app_not_built"), status=503, content_type="text/plain; charset=utf-8")
    return HttpResponse(index.read_bytes(), content_type="text/html; charset=utf-8")


def _approval_age():
    from django.conf import settings
    return settings.APPROVAL_MAX_AGE


@api("POST", auth=False)
def login_view(request):
    data = body_json(request)
    user = authenticate(request, username=data.get("username", ""),
                        password=data.get("password", ""))
    if user is None or user.body is None:
        raise Refused("bad_credentials", 401)
    login(request, user)
    request.session["approved_at"] = int(time.time())
    return JsonResponse({"user": user_json(user)})


@api("POST", auth=False)      # leaving twice, or after the session ended, is not an error
def logout_view(request):
    logout(request)
    return JsonResponse({})


@api("POST")
def confirm_password(request):
    """The signer authenticates again just before signing."""
    if not request.who.check_password(body_json(request).get("password", "")):
        raise Refused("bad_credentials", 401)
    request.session["approved_at"] = int(time.time())
    return JsonResponse({"can_sign_until": request.session["approved_at"] + _approval_age()})


# --- Case files -------------------------------------------------------------

def summary(case_file):
    return {"uid": case_file.uid, "iuie": case_file.iuie, "subject": case_file.subject,
            "procedure": {"code": case_file.procedure_code, "name": case_file.procedure_name,
                          "version": case_file.procedure_version},
            "unit": {"id": case_file.unit_id, "name": case_file.unit.name},
            "status": case_file.status, "created_at": case_file.created_at,
            "concern": services.concern_of(case_file),
            "documents": case_file.documents.count(),
            "in_node": case_file.node_synced_at is not None}


def document_json(document, user=None):
    request = document.signing_requests.filter(status="open").first()
    slots = []
    if request:
        pending = request.slots.filter(signed_at="").order_by("order").first()
        slots = [{"order": s.order, "signer": s.signer.full_name, "signer_id": s.signer_id,
                  "signed_at": s.signed_at, "page": s.page, "x": s.x, "y": s.y,
                  "width": s.width, "height": s.height,
                  "yours": bool(user and pending and pending.pk == s.pk and s.signer_id == user.pk)}
                 for s in request.slots.all()]
    return {"uid": document.uid, "type": document.type, "title": document.title,
            "issuer": document.issuer, "issued_at": document.issued_at,
            "media_type": document.media_type, "hash": document.hash, "origin": document.origin,
            "interoperability": document.interoperability,
            "required_signature": document.required_signature, "state": document.state,
            "proposed": document.proposed, "reserved": document.reserved,
            "verification_code": document.verification_code,
            "concern": services.concern_of(document), "signatures": document.signatures,
            "final_certificate": document.final_certificate, "slots": slots,
            "history": [{"state": h.state, "hash": h.hash, "at": h.at, "by": h.actor}
                        for h in document.history.all()],
            "index_number": document.index_entry.number}


@api("GET", "POST")
def case_files(request):
    who = request.who
    if request.method == "POST":
        if isinstance(who, ServiceAccount):
            raise Refused("read_only_account", 403)
        data = body_json(request)
        unit = Unit.objects.filter(pk=data.get("unit"), body=who.body).first()
        if unit is None or not data.get("subject") or not data.get("procedure_code"):
            raise Refused("bad_request")
        case_file = services.create_case_file(
            who, unit=unit, procedure_code=data["procedure_code"],
            procedure_name=data.get("procedure_name", data["procedure_code"]),
            procedure_version=data.get("procedure_version", ""),
            subject=data["subject"], concern=data.get("concern"))
        _sync(case_file)
        return JsonResponse(summary(case_file), status=201)
    if getattr(who, "is_body_admin", False):
        raise Refused("admin_no_case_files", 403)
    items = CaseFile.objects.filter(body=who.body, unit__in=who.units.all()) \
        .select_related("unit").order_by("-id")
    return JsonResponse({"case_files": [summary(c) for c in items]})


@api("GET")
def case_file(request, uid):
    item = _case_file(request, uid)
    user = request.who if isinstance(request.who, User) else None
    return JsonResponse({
        **summary(item), "metadata": item.metadata, "access_level": item.access_level,
        "index_hash": services.index_hash(item),
        "documents": [document_json(d, user) for d in
                      item.documents.select_related("index_entry").order_by("index_entry__number")],
        "requests": [{"id": r.node_id, "asked": r.asked, "what": r.what, "purpose": r.purpose,
                      "status": r.status, "answer_document": r.answer_document,
                      "created_at": r.created_at} for r in item.requests.order_by("-id")]})


@api("GET")
def registers(request, uid):
    item = _case_file(request, uid)
    out = {name: [e.line() for e in model.objects.filter(case_file=item)]
           for name, model in (("trace", TraceEntry), ("access", AccessEntry), ("acts", ActEntry))}
    out["chains"] = {name: services.verify_chain(model, item) is None
                     for name, model in (("trace", TraceEntry), ("access", AccessEntry))}
    try:
        anchors = gateway.node(item.body).trace(item.uid)
        out["node"] = {"trace": anchors["trace"],
                       "registers_match_node": services.check_anchors(item, anchors["anchors"]) == []}
    except Exception:
        out["node"] = None
    return JsonResponse(out)


@api("POST")
def documents(request, uid):
    item = _case_file(request, uid)
    who = request.who
    machine = isinstance(who, ServiceAccount)
    if machine and not who.can_write:
        raise Refused("read_only_account", 403)
    upload = request.FILES.get("file")
    if upload is None or not request.POST.get("title"):
        raise Refused("bad_request")
    concern = request.POST.get("concern")
    document = services.add_document(
        item, who, data=upload.read(), title=request.POST["title"],
        type=request.POST.get("type", "documento"),
        media_type=upload.content_type or services.PDF,
        # What a machine sends enters as a proposal for a person to confirm (P5).
        origin="maquina" if machine else request.POST.get("origin", "creado"),
        proposed=machine,
        required_signature=request.POST.get("required_signature", "ninguna"),
        concern=json.loads(concern) if concern else None)
    return JsonResponse({**document_json(document), "node_synced": _sync(item)}, status=201)


@api("GET")
def document_content(request, uid, document_uid):
    item = _case_file(request, uid, work=False)
    document = _document(item, document_uid)
    who = request.who
    purpose = request.GET.get("purpose", "")
    if isinstance(who, User) and not purpose:
        purpose = t("default_purpose")
    data = services.read_document(item, document, who, purpose=purpose, via=_via(who),
                                  correlation=request.GET.get("correlation_id", ""))
    response = HttpResponse(data, content_type=document.media_type)
    response["X-Document-Hash"] = document.hash
    response["Content-Disposition"] = f'inline; filename="{document.uid}.pdf"'
    return response


@api("POST")
def put_to_signature(request, uid, document_uid):
    item = _case_file(request, uid)
    data = body_json(request)
    document = _document(item, document_uid)
    services.put_to_signature(document, request.who, kind=data.get("kind", "simple"),
                              slots=data.get("slots") or [])
    return JsonResponse({**document_json(document, request.who), "node_synced": _sync(item)})


@api("POST")
def sign(request, uid, document_uid):
    item = _case_file(request, uid, work=False)
    document = _document(item, document_uid)
    approved = request.session.get("approved_at", 0)
    if time.time() - approved > _approval_age():
        raise Refused("approval_too_old", 403)
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(approved))
    services.sign(document, request.who, approved_at=stamp)
    document.refresh_from_db()
    return JsonResponse({**document_json(document, request.who), "node_synced": _sync(item)})


@api("POST")
def withdraw(request, uid, document_uid):
    item = _case_file(request, uid)
    document = _document(item, document_uid)
    services.withdraw(document, request.who, reason=body_json(request).get("reason", ""))
    return JsonResponse({**document_json(document, request.who), "node_synced": _sync(item)})


@api("POST")
def requests_view(request, uid):
    item = _case_file(request, uid)
    data = body_json(request)
    created = exchange.ask(item, request.who, asked=data.get("asked", ""),
                           what=data.get("what", ""), purpose=data.get("purpose", ""))
    return JsonResponse({"id": created.node_id, "status": created.status}, status=201)


@api("GET")
def members(request):
    try:
        found = gateway.node(request.who.body).members()["members"]
    except Exception as failure:
        raise Refused("node_unreachable", 502) from failure
    return JsonResponse({"members": [m for m in found if m["code"] != request.who.body.code]})


@api("GET")
def package(request, uid):
    item = _case_file(request, uid)
    data = services.export_package(item, request.who)
    _sync(item)
    response = HttpResponse(data, content_type="application/zip")
    response["Content-Disposition"] = f'attachment; filename="{item.uid}.zip"'
    return response


@api("POST")
def import_view(request):
    who = request.who
    upload = request.FILES.get("file")
    unit = Unit.objects.filter(pk=request.POST.get("unit"), body=who.body).first()
    if upload is None or unit is None or isinstance(who, ServiceAccount) \
            or not who.units.filter(pk=unit.pk).exists():
        raise Refused("bad_request")
    item = services.import_package(upload.read(), who, unit=unit)
    return JsonResponse({**summary(item), "node_synced": _sync(item)}, status=201)


@api("GET")
def people(request):
    """The body's officials, to choose signers."""
    return JsonResponse({"people": [
        {"id": u.pk, "name": u.full_name, "units": [x.name for x in u.units.all()]}
        for u in User.objects.filter(body=request.who.body, role=User.OFFICIAL, is_active=True)]})


# --- Administration of a body (D32) -----------------------------------------

def _log(request, action, **detail):
    AdminLog.objects.create(body=request.who.body, actor=request.who.actor(), action=action,
                            detail=detail)


@api("GET", "POST", admin=True)
def admin_users(request):
    body = request.who.body
    if request.method == "POST":
        data = body_json(request)
        if not all(data.get(k) for k in ("username", "name", "person_id", "password")) \
                or data.get("role", "official") not in ("official", "admin"):
            raise Refused("bad_request")
        if User.objects.filter(username=data["username"]).exists():
            raise Refused("already_exists", 409)
        user = User.objects.create_user(
            username=data["username"], password=data["password"], full_name=data["name"],
            person_id=data["person_id"], body=body, role=data.get("role", "official"))
        user.units.set(Unit.objects.filter(body=body, pk__in=data.get("units", [])))
        _log(request, "crear_usuario", usuario=user.username, rol=user.role)
        return JsonResponse(user_json(user), status=201)
    return JsonResponse({
        "users": [{**user_json(u), "active": u.is_active} for u in body.users.order_by("username")],
        "units": [{"id": u.pk, "name": u.name} for u in body.units.all()],
        "log": [{"actor": e.actor["nombre"], "action": e.action, "detail": e.detail,
                 "at": e.at.isoformat()} for e in AdminLog.objects.filter(body=body).order_by("-id")[:50]]})


@api("POST", admin=True)
def admin_user(request, user_id):
    user = User.objects.filter(pk=user_id, body=request.who.body).first()
    if user is None:
        raise Refused("not_found", 404)
    data = body_json(request)
    if "units" in data:
        user.units.set(Unit.objects.filter(body=request.who.body, pk__in=data["units"]))
    if "active" in data and user.pk != request.who.pk:
        user.is_active = bool(data["active"])
        user.save(update_fields=["is_active"])
    _log(request, "modificar_usuario", usuario=user.username,
         cambios={k: data[k] for k in ("units", "active") if k in data})
    return JsonResponse({**user_json(user), "active": user.is_active})


@api("POST", admin=True)
def admin_units(request):
    name = body_json(request).get("name", "").strip()
    if not name:
        raise Refused("bad_request")
    unit, _ = Unit.objects.get_or_create(body=request.who.body, name=name)
    _log(request, "crear_unidad", unidad=name)
    return JsonResponse({"id": unit.pk, "name": unit.name}, status=201)
