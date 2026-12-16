"""Tests of the library alone, with a holder that only remembers what happened."""
import base64
import json
import time

import jwt
import pytest

from casefile_connector import generate_key, public_b64, sign_request, verify_request, TicketError
from casefile_connector.holder import ConnectorService, NotFound, PREFIX

CASE = "MUN-99001.01JF3Z07BY79KA1307SR9X4MV3"
DOC = "MUN-99001.01JF3Z0A5K2M4P6R8T0V2X4Z6B"
NODE, MEMBER = generate_key(), generate_key()


def ticket(scopes=("read",), *, case_file=CASE, holder="MUN-99001", key=NODE, lifetime=300,
           member_key=MEMBER):
    now = int(time.time())
    return jwt.encode({
        "iss": "node", "sub": "SSA-99002", "aud": holder, "jti": "t-1", "iat": now,
        "exp": now + lifetime, "case_file": case_file, "scope": list(scopes),
        "cnf": public_b64(member_key), "official": {"id": "SIM-0000201", "name": "Inventado"},
        "procedure": "MUESTRA-MEF-001", "purpose": "Informe sanitario"}, key, algorithm="EdDSA")


def signature(method, path, body=None, key=MEMBER):
    return sign_request(key, issuer="SSA-99002", audience="MUN-99001", method=method,
                        path=path, body=body)


class FakeHolder:
    member_code = "MUN-99001"
    node_public_key = public_b64(NODE)

    def __init__(self, fail_record=False):
        self.events, self.fail_record = [], fail_record

    def record_access(self, ticket, *, case_file, document, operation, allowed, reason=""):
        if self.fail_record:
            raise RuntimeError("register unavailable")
        self.events.append(("record", operation, allowed, reason))

    def read_index(self, ticket, case_file):
        self.events.append(("read", "index"))
        return {"case_file": {"identificador": case_file}, "index": {"entradas": []}}

    def read_document(self, ticket, case_file, document):
        self.events.append(("read", "document"))
        if document != DOC:
            raise NotFound(document)
        return b"%PDF-sample", {"identificador": document, "formato": "application/pdf"}

    def receive_document(self, ticket, case_file, metadata, content):
        self.events.append(("write", metadata["titulo"], content))
        return {"numero": 4}

    def read_package(self, ticket, case_file):
        self.events.append(("read", "package"))
        return b"PK"


def test_the_access_is_recorded_before_the_content_is_read():
    holder = FakeHolder()
    path = f"{PREFIX}/{CASE}/documents/{DOC}"
    reply = ConnectorService(holder).document(ticket=ticket(), signature=signature("GET", path),
                                              case_file=CASE, document=DOC)
    assert reply.status == 200 and reply.body == b"%PDF-sample"
    assert holder.events == [("record", "document", True, ""), ("read", "document")]
    metadata = json.loads(base64.b64decode(reply.headers["X-Document-Metadata"]))
    assert metadata["identificador"] == DOC


def test_no_record_no_access():
    holder = FakeHolder(fail_record=True)
    path = f"{PREFIX}/{CASE}"
    with pytest.raises(RuntimeError):
        ConnectorService(holder).index(ticket=ticket(), signature=signature("GET", path),
                                       case_file=CASE)
    assert holder.events == []


@pytest.mark.parametrize("token, code, status", [
    (lambda: ticket(lifetime=-10), "ticket_expired", 401),
    (lambda: ticket(key=generate_key()), "ticket_invalid", 401),
    (lambda: ticket(holder="MUN-99003"), "ticket_invalid", 401),
    (lambda: ticket(case_file="MUN-99001.01JF3Z07BY79KA1307SR9X4MV4"), "ticket_other_case_file", 403),
    (lambda: "not-a-ticket", "ticket_invalid", 401),
])
def test_a_bad_ticket_reads_nothing(token, code, status):
    holder = FakeHolder()
    path = f"{PREFIX}/{CASE}"
    reply = ConnectorService(holder).index(ticket=token(), signature=signature("GET", path),
                                           case_file=CASE)
    assert reply.status == status and json.loads(reply.body)["error"] == code
    assert not any(event[0] == "read" for event in holder.events)


def test_a_read_ticket_cannot_write_or_take_the_package():
    holder = FakeHolder()
    service = ConnectorService(holder)
    body = json.dumps({"metadata": {"titulo": "x"}, "content": ""}).encode()
    write = service.receive(ticket=ticket(), case_file=CASE, body=body,
                            signature=signature("POST", f"{PREFIX}/{CASE}/documents", body))
    package = service.package(ticket=ticket(), case_file=CASE,
                              signature=signature("GET", f"{PREFIX}/{CASE}/package"))
    assert write.status == 403 and package.status == 403
    assert holder.events == []


def test_a_stolen_ticket_is_useless_without_the_members_key_and_the_refusal_is_recorded():
    holder = FakeHolder()
    path = f"{PREFIX}/{CASE}"
    thief = generate_key()
    reply = ConnectorService(holder).index(ticket=ticket(), case_file=CASE,
                                           signature=signature("GET", path, key=thief))
    assert reply.status == 401
    assert holder.events == [("record", "index", False, "request_signature_invalid")]


def test_a_document_is_received_with_a_contribute_ticket():
    holder = FakeHolder()
    body = json.dumps({"metadata": {"titulo": "Informe sanitario"},
                       "content": base64.b64encode(b"%PDF-report").decode()}).encode()
    reply = ConnectorService(holder).receive(
        ticket=ticket(("read", "contribute")), case_file=CASE, body=body,
        signature=signature("POST", f"{PREFIX}/{CASE}/documents", body))
    assert reply.status == 201 and json.loads(reply.body) == {"numero": 4}
    assert holder.events == [("record", "receive", True, ""),
                             ("write", "Informe sanitario", b"%PDF-report")]


def test_a_signed_request_cannot_be_replayed_on_another_operation():
    key = generate_key()
    token = sign_request(key, issuer="A", audience="node", method="GET", path="/members")
    assert verify_request(token, public_key=public_b64(key), audience="node", method="GET",
                          path="/members")["iss"] == "A"
    for changed in ({"method": "POST"}, {"path": "/case-files/x"}, {"body": b"{}"},
                    {"audience": "other"}):
        arguments = {"audience": "node", "method": "GET", "path": "/members", "body": None}
        arguments.update(changed)
        with pytest.raises(TicketError):
            verify_request(token, public_key=public_b64(key), **arguments)
