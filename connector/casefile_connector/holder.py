"""The four operations a system implements to be a member (the holder's side).

    GET  /connector/case-files/{uid}                  index and metadata
    GET  /connector/case-files/{uid}/documents/{id}   one document
    POST /connector/case-files/{uid}/documents        receive a document
    GET  /connector/case-files/{uid}/package          the whole package

A system provides a ``Holder``: how to read and write its own storage, and how
to write its access register. ``ConnectorService`` does the rest and fixes the
order: the ticket is checked, then **the access is recorded, then the content is
read**. A system cannot implement the read and forget the record, because the
read is not reachable without it (invariant 3).
"""
import base64
import json
from dataclasses import dataclass
from typing import Protocol

from .tokens import Ticket, TicketError, verify_request, verify_ticket

PREFIX = "/connector/case-files"


class NotFound(Exception):
    pass


class Rejected(Exception):
    """What was sent cannot be accepted, for example a file that does not
    match its declared hash."""


class Holder(Protocol):
    member_code: str
    node_public_key: str

    def record_access(self, ticket: Ticket, *, case_file: str, document: str | None,
                      operation: str, allowed: bool, reason: str = "") -> None:
        """Write the access register. Called before any content is read. An
        exception here stops the operation: no record, no access."""

    def read_index(self, ticket: Ticket, case_file: str) -> dict: ...

    def read_document(self, ticket: Ticket, case_file: str, document: str) -> tuple[bytes, dict]:
        """Return the file and its metadata."""

    def receive_document(self, ticket: Ticket, case_file: str, metadata: dict,
                         content: bytes) -> dict:
        """Incorporate a document sent by another member; return its index entry."""

    def read_package(self, ticket: Ticket, case_file: str) -> bytes: ...


@dataclass
class Reply:
    status: int
    body: bytes
    content_type: str = "application/json"
    headers: dict | None = None

    @classmethod
    def json(cls, value, status=200):
        return cls(status, json.dumps(value, ensure_ascii=False).encode("utf-8"))

    @classmethod
    def error(cls, status, code, detail=""):
        return cls.json({"error": code, "detail": detail}, status)


class ConnectorService:
    def __init__(self, holder: Holder):
        self.holder = holder

    def _admit(self, *, ticket_token, signature, method, path, body, case_file, scope,
               document=None, operation):
        holder = self.holder
        ticket = verify_ticket(ticket_token, node_public_key=holder.node_public_key,
                               holder=holder.member_code, case_file=case_file, scope=scope)
        try:
            # The bearer must be the member the ticket was issued to.
            verify_request(signature, public_key=ticket.member_key,
                           audience=holder.member_code, method=method, path=path,
                           body=body, issuer=ticket.member)
        except TicketError as error:
            holder.record_access(ticket, case_file=case_file, document=document,
                                 operation=operation, allowed=False, reason=error.code)
            raise
        holder.record_access(ticket, case_file=case_file, document=document,
                             operation=operation, allowed=True)
        return ticket

    def _guard(self, work):
        try:
            return work()
        except TicketError as error:
            status = 403 if error.code in ("ticket_scope", "ticket_other_case_file") else 401
            return Reply.error(status, error.code, error.detail)
        except NotFound as error:
            return Reply.error(404, "not_found", str(error))
        except Rejected as error:
            return Reply.error(422, "rejected", str(error))

    def index(self, *, ticket, signature, case_file) -> Reply:
        path = f"{PREFIX}/{case_file}"

        def work():
            admitted = self._admit(ticket_token=ticket, signature=signature, method="GET",
                                   path=path, body=None, case_file=case_file, scope="read",
                                   operation="index")
            return Reply.json(self.holder.read_index(admitted, case_file))
        return self._guard(work)

    def document(self, *, ticket, signature, case_file, document) -> Reply:
        path = f"{PREFIX}/{case_file}/documents/{document}"

        def work():
            admitted = self._admit(ticket_token=ticket, signature=signature, method="GET",
                                   path=path, body=None, case_file=case_file, scope="read",
                                   document=document, operation="document")
            content, metadata = self.holder.read_document(admitted, case_file, document)
            return Reply(200, content, metadata.get("formato", "application/octet-stream"),
                         {"X-Document-Metadata": base64.b64encode(
                             json.dumps(metadata, ensure_ascii=False).encode()).decode()})
        return self._guard(work)

    def receive(self, *, ticket, signature, case_file, body: bytes) -> Reply:
        path = f"{PREFIX}/{case_file}/documents"

        def work():
            admitted = self._admit(ticket_token=ticket, signature=signature, method="POST",
                                   path=path, body=body, case_file=case_file,
                                   scope="contribute", operation="receive")
            try:
                payload = json.loads(body)
                content = base64.b64decode(payload["content"])
                metadata = payload["metadata"]
            except (ValueError, KeyError, TypeError) as error:
                return Reply.error(400, "bad_request", str(error))
            return Reply.json(self.holder.receive_document(admitted, case_file, metadata,
                                                           content), 201)
        return self._guard(work)

    def package(self, *, ticket, signature, case_file) -> Reply:
        path = f"{PREFIX}/{case_file}/package"

        def work():
            admitted = self._admit(ticket_token=ticket, signature=signature, method="GET",
                                   path=path, body=None, case_file=case_file,
                                   scope="package", operation="package")
            return Reply(200, self.holder.read_package(admitted, case_file), "application/zip")
        return self._guard(work)
