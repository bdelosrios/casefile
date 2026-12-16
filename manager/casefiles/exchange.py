"""The manager as a member of the node: asking, and answering through the four
operations of the connector. Nothing here is private to the manager (ADR 0001)."""
from django.db import transaction

from casefile_connector.clients import RemoteError
from casefile_connector.holder import NotFound, Rejected
from casefile_format.hashing import sha256_hex
from casefile_signer import SigningError, verify
from core.text import Refused

from . import gateway, services
from .models import CaseFile, Document, OutgoingRequest


def _ticket_actor(ticket) -> dict:
    resident = ticket.allows("resident")
    return {"tipo": "interesado" if resident else "organismo",
            "identificador": ticket.official.get("id", ""),
            "nombre": ticket.official.get("name", ""),
            "organismo": ticket.member}


class ManagerHolder:
    """What the connector needs from this manager, for one body."""

    def __init__(self, body):
        self.body, self.member_code = body, body.code

    @property
    def node_public_key(self):
        return gateway.node_public_key()

    def _case_file(self, uid) -> CaseFile:
        case_file = CaseFile.objects.filter(uid=uid, body=self.body).first()
        if case_file is None:
            raise NotFound(uid)
        return case_file

    def record_access(self, ticket, *, case_file, document, operation, allowed, reason=""):
        with transaction.atomic():
            services.record_access(
                self._case_file(case_file), _ticket_actor(ticket),
                purpose=ticket.purpose, via="nodo", allowed=allowed, document=document,
                correlation=f"ticket:{ticket.id}")

    def read_index(self, ticket, case_file):
        item = self._case_file(case_file)
        return {"case_file": services.case_file_metadata(item), "index": services.index_of(item),
                "documents": [services.document_metadata(d) for d in item.documents.all()]}

    def read_document(self, ticket, case_file, document):
        item = self._case_file(case_file)
        found = item.documents.filter(uid=document).first()
        if found is None:
            raise NotFound(document)
        data = services._bytes(found)
        if sha256_hex(data) != found.hash:
            raise NotFound(document)
        return data, services.document_metadata(found)

    @transaction.atomic
    def receive_document(self, ticket, case_file, metadata, content):
        """Incorporate what another body sends, marked as received by
        interoperability with the body it comes from (DS 10, art. 24)."""
        item = self._case_file(case_file)
        if sha256_hex(content) != metadata.get("hash"):
            raise Rejected("hash_mismatch")
        if not metadata.get("titulo") or not metadata.get("tipo"):
            raise Rejected("metadata_incomplete")
        if Document.objects.filter(uid=metadata.get("identificador")).exists():
            raise Rejected("document_already_incorporated")
        signed = metadata.get("firmas")
        checks = []
        if metadata.get("formato", services.PDF) == services.PDF:
            try:
                checks = verify(content, gateway.signing_root())
            except SigningError:
                checks = []
        actor = _ticket_actor(ticket)
        document = services.add_document(
            item, None, data=content, title=metadata["titulo"], type=metadata["tipo"],
            media_type=metadata.get("formato", services.PDF), origin="interoperabilidad",
            issuer=metadata.get("emisor"), issued_at=metadata.get("fecha_emision"),
            folio=metadata.get("folio", ""),
            verification_code=metadata.get("codigo_verificacion", ""),
            required_signature=signed["tipo"] if signed else "ninguna",
            received_signed=signed if signed else None,
            uid=metadata.get("identificador"), actor=actor,
            interoperability={
                "organismo_origen": metadata.get("emisor") or {"codigo": ticket.member, "nombre": ""},
                "servicio": "Nodo de intercambio (prototipo)",
                **({"solicitud": str(ticket.request)} if ticket.request else {})})
        if ticket.request:
            OutgoingRequest.objects.filter(case_file=item, node_id=int(ticket.request)).update(
                status="answered", answer_document=document.uid)
            services.trace(item, "responder", actor, document=document,
                           detail={"solicitud": str(ticket.request)})
        try:
            services.sync_node(item)
        except Exception:
            pass
        entry = document.index_entry
        return {"numero": entry.number, "documento": document.uid, "hash": document.hash,
                "firmas_verificadas": [{"valida": c["valid"], "confiable": c["trusted"],
                                        "firmante": c.get("signer", "")} for c in checks]}

    def read_package(self, ticket, case_file):
        return services.export_package(self._case_file(case_file), None,
                                       actor=_ticket_actor(ticket))


@transaction.atomic
def ask(case_file, user, *, asked: str, what: str, purpose: str) -> OutgoingRequest:
    """Ask another body for something on a case file (D22). The node creates
    the grant; the other body finds the request in its inbox."""
    services.require_work(user, case_file)
    if not what.strip() or not purpose.strip():
        raise Refused("purpose_required")
    try:
        services.sync_node(case_file)
        answer = gateway.node(case_file.body).ask(
            case_file.uid, asked=asked, what=what, purpose=purpose,
            official={"id": user.person_id, "name": user.full_name})
    except RemoteError as failure:
        raise Refused("node_unreachable", 502, failure.code) from failure
    request = OutgoingRequest.objects.create(
        case_file=case_file, node_id=answer["id"], asked=answer.get("asked", {"code": asked}),
        what=what, purpose=purpose, created_at=services.now())
    services.trace(case_file, "solicitar", user.actor(),
                   detail={"a": asked, "solicitud": str(answer["id"]), "finalidad": purpose})
    return request
