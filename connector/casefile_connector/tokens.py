"""Signed requests between systems, and the tickets the node issues (D7).

A **signed request** is a short-lived token made by the calling member with its
own key. It names who calls, whom, the method, the path and the hash of the
body, so it cannot be replayed on another operation.

A **ticket** is issued by the node after it has checked the grant and written
its trace. It names the case file, the scope, the member and the official who
ask, the procedure and the purpose. The holder checks it with the node's public
key and needs nothing else from the node to answer.
"""
import hashlib
import time
import uuid
from dataclasses import dataclass, field

import jwt

from .keys import load_public_key

ALGORITHM = "EdDSA"
TICKET_AUDIENCE_NODE = "node"
REQUEST_LIFETIME = 60
SCOPES = ("read", "contribute", "package", "resident")


class TicketError(Exception):
    """The ticket or the signed request was refused. ``code`` is stable."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code, self.detail = code, detail


def _body_hash(body: bytes | None) -> str:
    return hashlib.sha256(body or b"").hexdigest()


def sign_request(key, *, issuer: str, audience: str, method: str, path: str,
                 body: bytes | None = None, now: float | None = None) -> str:
    issued = int(now if now is not None else time.time())
    return jwt.encode(
        {"iss": issuer, "aud": audience, "iat": issued, "exp": issued + REQUEST_LIFETIME,
         "jti": uuid.uuid4().hex, "htm": method.upper(), "htu": path, "bh": _body_hash(body)},
        key, algorithm=ALGORITHM)


def verify_request(token: str, *, public_key, audience: str, method: str, path: str,
                   body: bytes | None = None, issuer: str | None = None) -> dict:
    if isinstance(public_key, str):
        public_key = load_public_key(public_key)
    try:
        claims = jwt.decode(token, public_key, algorithms=[ALGORITHM], audience=audience,
                            options={"require": ["iss", "aud", "exp", "iat", "htm", "htu", "bh"]})
    except jwt.PyJWTError as error:
        raise TicketError("request_signature_invalid", str(error)) from error
    if issuer is not None and claims["iss"] != issuer:
        raise TicketError("request_signature_invalid", "issuer")
    if claims["htm"] != method.upper() or claims["htu"] != path:
        raise TicketError("request_signature_invalid", "method or path")
    if claims["bh"] != _body_hash(body):
        raise TicketError("request_signature_invalid", "body")
    return claims


def unverified_issuer(token: str) -> str:
    """Who claims to have signed, so that the right public key can be looked up."""
    try:
        return jwt.decode(token, options={"verify_signature": False})["iss"]
    except (jwt.PyJWTError, KeyError) as error:
        raise TicketError("request_signature_invalid", str(error)) from error


@dataclass(frozen=True)
class Ticket:
    id: str
    case_file: str
    scopes: tuple[str, ...]
    member: str            # the member the ticket was issued to
    member_key: str        # its public key: the bearer must sign with it
    holder: str            # the member that must answer
    official: dict         # {"id", "name"} of the person responsible
    procedure: str
    purpose: str
    grant: str = ""
    request: str = ""
    expires_at: int = 0
    claims: dict = field(default_factory=dict, compare=False)

    def allows(self, scope: str) -> bool:
        return scope in self.scopes


def verify_ticket(token: str, *, node_public_key, holder: str, case_file: str,
                  scope: str) -> Ticket:
    """Check a ticket as the holder: issued by the node, for me, for this case
    file, with this scope, not expired."""
    if isinstance(node_public_key, str):
        node_public_key = load_public_key(node_public_key)
    try:
        claims = jwt.decode(
            token, node_public_key, algorithms=[ALGORITHM], audience=holder,
            issuer=TICKET_AUDIENCE_NODE,
            options={"require": ["iss", "aud", "exp", "jti", "sub", "case_file", "scope"]})
    except jwt.ExpiredSignatureError as error:
        raise TicketError("ticket_expired") from error
    except jwt.PyJWTError as error:
        raise TicketError("ticket_invalid", str(error)) from error
    if claims["case_file"] != case_file:
        raise TicketError("ticket_other_case_file")
    if scope not in claims["scope"]:
        raise TicketError("ticket_scope", scope)
    return Ticket(
        id=claims["jti"], case_file=claims["case_file"], scopes=tuple(claims["scope"]),
        member=claims["sub"], member_key=claims.get("cnf", ""), holder=claims["aud"],
        official=claims.get("official", {}), procedure=claims.get("procedure", ""),
        purpose=claims.get("purpose", ""), grant=claims.get("grant", ""),
        request=claims.get("request", ""), expires_at=claims["exp"], claims=claims)
