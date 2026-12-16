"""The calling side: talking to the node, and to another member's connector."""
import base64
import json

import httpx

from .holder import PREFIX
from .keys import public_b64
from .tokens import TICKET_AUDIENCE_NODE, sign_request


class RemoteError(Exception):
    def __init__(self, status: int, code: str, detail: str = ""):
        super().__init__(f"{status} {code} {detail}".strip())
        self.status, self.code, self.detail = status, code, detail


def _raise(response):
    if response.status_code >= 400:
        try:
            data = response.json()
        except ValueError:
            data = {}
        raise RemoteError(response.status_code, data.get("error", "error"),
                          str(data.get("detail", ""))[:500])
    return response


class NodeClient:
    """A member's view of the node. Every call is signed with the member's key."""

    def __init__(self, base_url: str, member_code: str, key, *, transport=None, timeout=20):
        self.member_code, self.key = member_code, key
        self.http = httpx.Client(base_url=base_url.rstrip("/"), transport=transport,
                                 timeout=timeout)

    def _call(self, method, path, payload=None):
        body = None if payload is None else json.dumps(payload, ensure_ascii=False).encode()
        token = sign_request(self.key, issuer=self.member_code, audience=TICKET_AUDIENCE_NODE,
                             method=method, path=path, body=body)
        headers = {"Authorization": f"Bearer {token}"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        response = _raise(self.http.request(method, path, content=body, headers=headers))
        return response.json() if response.content else None

    def info(self):
        return _raise(self.http.get("/.well-known/node.json")).json()

    def members(self):
        return self._call("GET", "/members")

    def register_case_file(self, uid, record: dict):
        return self._call("PUT", f"/case-files/{uid}", record)

    def resolve(self, uid):
        return self._call("GET", f"/case-files/{uid}")

    def grant(self, uid, *, grantee, scopes, purpose, procedure="", expires_at=None):
        return self._call("POST", f"/case-files/{uid}/grants", {
            "grantee": grantee, "scopes": scopes, "purpose": purpose,
            "procedure": procedure, "expires_at": expires_at})

    def revoke(self, uid, grant_id):
        return self._call("DELETE", f"/case-files/{uid}/grants/{grant_id}")

    def ask(self, uid, *, asked, what, purpose, official, scopes=("read", "contribute")):
        """Ask another body for something on a case file (prototype D22). The
        request creates the grant that lets it answer."""
        return self._call("POST", f"/case-files/{uid}/requests", {
            "asked": asked, "what": what, "purpose": purpose, "official": official,
            "scopes": list(scopes)})

    def inbox(self):
        return self._call("GET", "/requests/inbox")

    def outbox(self):
        return self._call("GET", "/requests/outbox")

    def answer(self, request_id, *, document):
        return self._call("POST", f"/requests/{request_id}/answer", {"document": document})

    def ticket(self, uid, *, official, purpose, scopes=("read",), request=""):
        return self._call("POST", f"/case-files/{uid}/tickets", {
            "official": official, "purpose": purpose, "scopes": list(scopes),
            "request": request})

    def trace(self, uid):
        return self._call("GET", f"/case-files/{uid}/trace")


class PeerClient:
    """Calling another member's connector with a ticket."""

    def __init__(self, member_code: str, key, *, transport=None, timeout=30):
        self.member_code, self.key = member_code, key
        self.http = httpx.Client(transport=transport, timeout=timeout)

    def _call(self, method, base_url, holder, path, ticket, body=None):
        signature = sign_request(self.key, issuer=self.member_code, audience=holder,
                                 method=method, path=path, body=body)
        headers = {"Authorization": f"Bearer {ticket}", "X-Member-Signature": signature}
        if body is not None:
            headers["Content-Type"] = "application/json"
        return _raise(self.http.request(method, base_url.rstrip("/") + path, content=body,
                                        headers=headers))

    def index(self, base_url, holder, case_file, ticket) -> dict:
        return self._call("GET", base_url, holder, f"{PREFIX}/{case_file}", ticket).json()

    def document(self, base_url, holder, case_file, document, ticket) -> tuple[bytes, dict]:
        response = self._call("GET", base_url, holder,
                              f"{PREFIX}/{case_file}/documents/{document}", ticket)
        metadata = json.loads(base64.b64decode(response.headers["X-Document-Metadata"]))
        return response.content, metadata

    def send(self, base_url, holder, case_file, ticket, *, metadata: dict, content: bytes) -> dict:
        body = json.dumps({"metadata": metadata,
                           "content": base64.b64encode(content).decode()},
                          ensure_ascii=False).encode()
        return self._call("POST", base_url, holder, f"{PREFIX}/{case_file}/documents",
                          ticket, body).json()

    def package(self, base_url, holder, case_file, ticket) -> bytes:
        return self._call("GET", base_url, holder, f"{PREFIX}/{case_file}/package",
                          ticket).content


__all__ = ["NodeClient", "PeerClient", "RemoteError", "public_b64"]
