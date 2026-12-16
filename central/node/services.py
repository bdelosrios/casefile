import datetime as dt
import time
import uuid

import jwt
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from casefile_format.hashing import GENESIS, chain_hash

from .keys import node_key, pseudonym
from .models import (Anchor, CaseFileRecord, ConcernLink, DocumentRecord, Grant, Member,
                     TraceRecord)


def now_text() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


@transaction.atomic
def trace(*, case_file_uid, action, requesting_body, result, holder_body="", official=None,
          procedure="", purpose="", authorization="", ticket="", scopes=(), reason=""):
    """Append to the trace. The chain is one for the whole node."""
    last = TraceRecord.objects.select_for_update().order_by("-n").first()
    record = TraceRecord(
        n=(last.n + 1) if last else 1, case_file_uid=case_file_uid, action=action,
        requesting_body=requesting_body, holder_body=holder_body, official=official or {},
        procedure=procedure, purpose=purpose, authorization=str(authorization or ""),
        ticket=ticket, scopes=list(scopes), result=result, reason=reason, at=now_text(),
        previous_hash=last.hash if last else GENESIS)
    record.hash = chain_hash({**record.body(), "hash_anterior": record.previous_hash})
    record.save()
    return record


def verify_trace() -> int | None:
    """Return the number of the first broken entry, or None when the chain holds."""
    previous = GENESIS
    for record in TraceRecord.objects.order_by("n"):
        if (record.previous_hash != previous
                or record.hash != chain_hash({**record.body(), "hash_anterior": previous})):
            return record.n
        previous = record.hash
    return None


def _link(record, document, concerns):
    for concern in concerns or []:
        ConcernLink.objects.create(case_file=record, document=document,
                                   pseudonym=pseudonym(concern["person"]),
                                   relation=concern["relation"])


@transaction.atomic
def register(member: Member, uid: str, data: dict) -> CaseFileRecord:
    record = CaseFileRecord.objects.filter(uid=uid).first()
    if record and record.holder_id != member.id:
        raise PermissionError("not_the_holder")
    created = record is None
    record = record or CaseFileRecord(uid=uid, holder=member)
    record.iuie = data.get("iuie", "")
    record.procedure_code = data.get("procedure_code", "")
    record.procedure_name = data.get("procedure_name", "")
    record.index_hash = data["index_hash"]
    record.entries = data.get("entries", 0)
    record.save()
    record.concerns.all().delete()
    record.documents.all().delete()
    _link(record, None, data.get("concerns"))
    for item in data.get("documents", []):
        document = DocumentRecord.objects.create(
            case_file=record, uid=item["uid"], file_hash=item["hash"],
            type=item.get("type", ""), state=item.get("state", ""))
        _link(record, document, item.get("concerns"))
    Anchor.objects.create(case_file=record, index_hash=record.index_hash,
                          trace_head=data.get("trace_head", GENESIS),
                          access_head=data.get("access_head", GENESIS))
    trace(case_file_uid=uid, action="register" if created else "update",
          requesting_body=member.code, holder_body=member.code,
          procedure=record.procedure_code, result="allowed")
    return record


def active_grant(record: CaseFileRecord, member: Member, scopes) -> Grant | None:
    for grant in record.grants.filter(grantee=member, revoked_at__isnull=True).order_by("-id"):
        if grant.expires_at and grant.expires_at <= timezone.now():
            continue
        if set(scopes) <= set(grant.scopes):
            return grant
    return None


def issue_ticket(*, record: CaseFileRecord, member_code: str, member_key: str, scopes,
                 official: dict, purpose: str, grant: str = "", request: str = "") -> tuple[str, str]:
    ticket_id = uuid.uuid4().hex
    issued = int(time.time())
    token = jwt.encode({
        "iss": "node", "sub": member_code, "aud": record.holder.code, "jti": ticket_id,
        "iat": issued, "exp": issued + settings.TICKET_LIFETIME, "case_file": record.uid,
        "scope": list(scopes), "cnf": member_key, "official": official,
        "procedure": record.procedure_code, "purpose": purpose, "grant": str(grant),
        "request": str(request)}, node_key(), algorithm="EdDSA")
    return ticket_id, token
