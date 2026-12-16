"""The whole second system: an inbox of requests from other bodies, reading
their case files with a ticket, and answering with a signed report."""
import datetime as dt
import hashlib
import io
import json
from functools import lru_cache, wraps

import httpx
from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.http import HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from reportlab.lib.pagesizes import LETTER
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from ulid import ULID

from casefile_connector import load_private_key
from casefile_connector.clients import NodeClient, PeerClient, RemoteError
from casefile_signer import Mark, SigningClient, SigningError, prepare, sign, verify

from .models import Report

pdfmetrics.registerFont(TTFont("Vera", "Vera.ttf"))
pdfmetrics.registerFont(TTFont("Vera-Bold", "VeraBd.ttf"))
DEFAULT_PURPOSE = "Responder la solicitud de informe"


def key():
    return load_private_key(settings.MEMBER_KEY)


def node():
    return NodeClient(settings.NODE_URL, settings.BODY_CODE, key())


def peer():
    return PeerClient(settings.BODY_CODE, key())


def signing():
    return SigningClient(settings.SIGNING_URL, settings.BODY_CODE, key())


@lru_cache
def signing_root():
    return httpx.get(f"{settings.SIGNING_URL}/.well-known/signing.json",
                     timeout=10).json()["root_certificate"]


LANGUAGES = {"es": "es-CL", "en": "en"}      # language chosen -> locale file


def language(request) -> str:
    """The language the person chose (the ``lang`` cookie, the same in every
    service of the demonstration), or the default of the installation."""
    import os
    chosen = request.COOKIES.get("lang")
    default = os.environ.get("DEFAULT_LANGUAGE", "en")
    return chosen if chosen in LANGUAGES else (default if default in LANGUAGES else "en")


def error(status, code, message=""):
    return JsonResponse({"error": code, "message": message}, status=status)


def official(view):
    @csrf_exempt
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return error(401, "login_required", "Debe iniciar sesión.")
        if request.method != "GET" and request.headers.get("X-Requested-With") != "casefile":
            return error(403, "forbidden")
        try:
            return view(request, *args, **kwargs)
        except RemoteError as failure:
            return error(502 if failure.status >= 500 else failure.status, failure.code,
                         "El nodo o el otro organismo rechazó la operación.")
        except SigningError as failure:
            return error(502, failure.code, "El servicio de firma no pudo firmar.")
    return wrapper


def me(request):
    user = request.user
    return {"id": user.username, "name": user.get_full_name() or user.username}


def person(request):
    return {"id": request.user.last_name or request.user.username,
            "name": request.user.first_name or request.user.username}


@csrf_exempt
def session(request):
    if request.method == "POST":
        data = json.loads(request.body or b"{}")
        user = authenticate(request, username=data.get("username"), password=data.get("password"))
        if user is None:
            return error(401, "bad_credentials", "Usuario o contraseña incorrectos.")
        login(request, user)
    elif request.method == "DELETE":
        logout(request)
    user = request.user if request.user.is_authenticated else None
    return JsonResponse({"user": user and {"name": user.first_name, "id": user.last_name},
                         "body": {"code": settings.BODY_CODE, "name": settings.BODY_NAME}})


def _request(request_id):
    for item in node().inbox()["requests"]:
        if item["id"] == request_id:
            return item
    return None


@official
def inbox(request):
    sent = {r.request_id: r for r in Report.objects.all()}
    items = node().inbox()["requests"]
    for item in items:
        report = sent.get(item["id"])
        item["report"] = report and {"uid": report.uid, "title": report.title,
                                     "index_number": report.index_number}
    return JsonResponse({"requests": items})


def _ticket(request, item, scopes, purpose=""):
    return node().ticket(item["case_file"], official=person(request),
                         purpose=purpose or DEFAULT_PURPOSE, scopes=scopes,
                         request=str(item["id"]))["ticket"]


@official
def open_case_file(request, request_id):
    """Look the case file up through the node and read its index at the holder."""
    item = _request(request_id)
    if item is None:
        return error(404, "not_found")
    holder = item["asking"]
    answer = peer().index(holder["connector_url"], holder["code"], item["case_file"],
                          _ticket(request, item, ["read"], request.GET.get("purpose", "")))
    hashes = {e["documento"]: e["hash"] for e in answer["index"]["entradas"]}
    return JsonResponse({
        "request": item, "case_file": answer["case_file"],
        "documents": [{"uid": d["identificador"], "title": d["titulo"], "type": d["tipo"],
                       "state": d["firma"].get("estado", "incorporado"),
                       "index_hash": hashes.get(d["identificador"])}
                      for d in answer["documents"]]})


@official
def read_document(request, request_id, document):
    """Read one document, then check it against the index and check its
    signatures: a document authenticated once is valid for everyone."""
    item = _request(request_id)
    if item is None:
        return error(404, "not_found")
    holder = item["asking"]
    ticket = _ticket(request, item, ["read"], request.GET.get("purpose", ""))
    index = peer().index(holder["connector_url"], holder["code"], item["case_file"], ticket)
    expected = {e["documento"]: e["hash"] for e in index["index"]["entradas"]}.get(document)
    content, metadata = peer().document(holder["connector_url"], holder["code"],
                                        item["case_file"], document, ticket)
    digest = hashlib.sha256(content).hexdigest()
    try:
        signatures = verify(content, signing_root())
    except SigningError:
        signatures = []
    check = {"hash": digest, "matches_index": digest == expected,
             "signatures": [{"signer": s.get("signer", ""), "valid": s["valid"],
                             "trusted": s["trusted"], "kind": s.get("kind", ""),
                             "seal": s.get("seal", "")} for s in signatures]}
    if request.GET.get("check") == "1":
        return JsonResponse(check)
    response = HttpResponse(content, content_type=metadata.get("formato", "application/pdf"))
    response["X-Check"] = json.dumps(check)
    return response


def _pdf(title, lines):
    buffer = io.BytesIO()
    page = canvas.Canvas(buffer, pagesize=LETTER)
    page.setTitle(title)
    page.setFont("Vera-Bold", 14)
    page.drawString(72, 720, title)
    page.setFont("Vera", 10)
    page.drawString(72, 700, settings.BODY_NAME)
    y = 670
    for line in lines:
        page.drawString(72, y, line[:100])
        y -= 16
    page.save()
    return buffer.getvalue()


@official
def answer(request, request_id):
    """Write a report, sign it with this body's seal, send it into the other
    body's case file and close the request."""
    item = _request(request_id)
    if item is None:
        return error(404, "not_found")
    if item["status"] != "open":
        return error(409, "request_closed", "La solicitud ya fue respondida.")
    data = json.loads(request.body or b"{}")
    title, text = data.get("title", "").strip(), data.get("text", "").strip()
    if not title or not text:
        return error(400, "bad_request", "Indique el título y el texto del informe.")
    who = person(request)
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    uid = f"{settings.BODY_CODE}.{ULID()}"
    frozen = prepare(_pdf(title, [f"Expediente: {item['case_file']}",
                                  f"Solicitud: {item['what']}", "", *text.splitlines()]),
                     [Mark("firma_1", 1, 72, 100, 220, 64)])
    signed = sign(frozen, field="firma_1", client=signing(), approver=who, approved_at=now,
                  document_hash=hashlib.sha256(frozen).hexdigest(), document=uid,
                  body_name=settings.BODY_NAME)
    (result,) = verify(signed, signing_root())
    digest = hashlib.sha256(signed).hexdigest()
    body = {"codigo": settings.BODY_CODE, "nombre": settings.BODY_NAME}
    metadata = {
        "identificador": uid, "tipo": settings.REPORT_TYPE, "titulo": title, "formato": "application/pdf",
        "emisor": body, "fecha_emision": now, "hash": digest,
        "firmas": {"documento": uid, "tipo": "simple", "firmas": [{
            "orden": 1, "firmante": {"identificador": who["id"], "nombre": who["name"]},
            "organismo": body, "tipo": "simple",
            "proveedor": "Servicio de firma simple del prototipo", "firmado_en": now,
            "sello": result["seal_fingerprint"],
            "marca": {"pagina": 1, "x": 72, "y": 100, "ancho": 220, "alto": 64}}],
            "certificado_final": {"emitido_en": now, "hash_documento_firmado": digest,
                                  "hash_en_firma": hashlib.sha256(frozen).hexdigest(),
                                  "firmantes": 1}}}
    holder = item["asking"]
    received = peer().send(holder["connector_url"], holder["code"], item["case_file"],
                           _ticket(request, item, ["read", "contribute"]),
                           metadata=metadata, content=signed)
    # This system's own storage: a folder and one table.
    settings.ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    path = settings.ARCHIVE_DIR / f"{uid}.pdf"
    path.write_bytes(signed)
    Report.objects.create(uid=uid, request_id=item["id"], case_file=item["case_file"],
                          holder=holder["code"], title=title, path=str(path), hash=digest,
                          signed_by=who["name"], index_number=received.get("numero"))
    node().answer(item["id"], document=uid)
    return JsonResponse({"document": uid, "hash": digest, "index_number": received.get("numero"),
                         "verified_by_holder": received.get("firmas_verificadas", [])},
                        status=201)


def index(request):
    """The one page of this system."""
    from pathlib import Path
    from django.shortcuts import render
    lang = language(request)
    strings = json.loads((Path(__file__).parent / "locale" / f"{LANGUAGES[lang]}.json").read_text("utf-8"))
    return render(request, "second/index.html", {"T": strings, "LANG": lang, "LANG_TAG": LANGUAGES[lang], "DATE_TAG": {"es": "es-CL", "en": "en-GB"}[lang], "body_name": settings.BODY_NAME})
