import base64
import datetime as dt
import json
from functools import wraps

from django.conf import settings
from django.http import JsonResponse
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from casefile_connector import TicketError, verify_request
from casefile_connector.tokens import unverified_issuer

from . import services
from .models import KeyUse, Seal

AUDIENCE = "signing"


def error(status, code, detail=""):
    return JsonResponse({"error": code, "detail": detail}, status=status)


def seal_required(view):
    """The caller is the system of a body that has a seal; it signs its request."""
    @csrf_exempt
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        header = request.headers.get("Authorization", "")
        token = header[7:] if header.startswith("Bearer ") else ""
        try:
            seal = Seal.objects.filter(body_code=unverified_issuer(token)).first()
            if seal is None:
                return error(401, "unknown_body")
            verify_request(token, public_key=seal.member_key, audience=AUDIENCE,
                           method=request.method, path=request.path,
                           body=request.body or None, issuer=seal.body_code)
        except TicketError as failure:
            return error(401, failure.code, failure.detail)
        request.seal = seal
        return view(request, *args, **kwargs)
    return wrapper


def info(request):
    root, issuing, _ = services.authority()
    return JsonResponse({"name": settings.SIGNING_NAME, "kind": services.KIND,
                         "root_certificate": root, "issuing_certificate": issuing,
                         "keys": "software"})


@csrf_exempt
@require_http_methods(["POST"])
def seals(request):
    if not settings.SIGNING_OPERATOR_TOKEN or \
            request.headers.get("X-Operator-Token") != settings.SIGNING_OPERATOR_TOKEN:
        return error(403, "operator_only")
    try:
        data = json.loads(request.body)
        seal = services.issue_seal(body_code=data["body_code"], body_name=data["body_name"],
                                   member_key=data["member_key"])
    except (ValueError, KeyError):
        return error(400, "bad_request")
    return JsonResponse({"body_code": seal.body_code, "chain": services.chain_pem(seal),
                         "expires_at": seal.expires_at.isoformat()}, status=201)


@seal_required
def seal(request):
    return JsonResponse({"body_code": request.seal.body_code, "kind": services.KIND,
                         "chain": services.chain_pem(request.seal),
                         "expires_at": request.seal.expires_at.isoformat()})


@seal_required
@require_http_methods(["POST"])
def signatures(request):
    seal = request.seal
    if seal.revoked_at or seal.expires_at <= timezone.now():
        return error(403, "seal_not_valid")
    try:
        data = json.loads(request.body)
        to_sign = base64.b64decode(data["data"])
        document_hash, approver = data["document_hash"], data["approver"]
        approved_at = parse_datetime(data["approved_at"])
        if not approver.get("id") or not approver.get("name") or approved_at is None:
            raise KeyError("approver")
    except (ValueError, KeyError, TypeError):
        return error(400, "bad_request")
    if data.get("kind", services.KIND) != services.KIND:
        # Invariant 6: this service signs simple signatures and says so.
        return error(400, "only_simple_signatures")
    age = (dt.datetime.now(dt.timezone.utc) - approved_at).total_seconds()
    if not -30 <= age <= settings.APPROVAL_MAX_AGE:
        return error(403, "approval_too_old")
    signature = services.sign(seal, data=to_sign, document_hash=document_hash,
                              document=data.get("document", ""), approver=approver,
                              approved_at=data["approved_at"])
    return JsonResponse({"signature": base64.b64encode(signature).decode(),
                         "kind": services.KIND, "algorithm": "sha256_rsa"}, status=201)


@seal_required
def uses(request):
    """A body sees every use of its own seal."""
    items = KeyUse.objects.filter(body_code=request.seal.body_code).order_by("-n")[:200]
    return JsonResponse({"uses": [{**u.body(), "hash": u.hash} for u in items]})
