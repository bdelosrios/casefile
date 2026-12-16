"""Signing PDFs with a body's seal (simple electronic signature) and checking
them. The key stays in the signing service: this library sends a hash and
receives a signature (invariant 6).

A document is prepared once, with one empty field per signer where its mark
goes; that file is frozen. Each signature fills one field as an incremental
update, so the earlier signatures stay valid (prototype D15).
"""
import asyncio
import base64
import datetime as dt
import io
import json
import warnings
from dataclasses import dataclass

import httpx

with warnings.catch_warnings():
    warnings.simplefilter("ignore")
    from asn1crypto import algos, pem, x509
    from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
    from pyhanko.pdf_utils.reader import PdfFileReader
    from pyhanko.pdf_utils.text import TextBoxStyle
    from pyhanko.sign import fields, signers
    from pyhanko.sign.validation import validate_pdf_signature
    from pyhanko.stamp import TextStampStyle
    from pyhanko_certvalidator import ValidationContext
    from pyhanko_certvalidator.registry import SimpleCertificateStore

from casefile_connector.tokens import sign_request

KIND = "simple"
AUDIENCE = "signing"


class SigningError(Exception):
    def __init__(self, code, detail=""):
        super().__init__(f"{code} {detail}".strip())
        self.code = code


@dataclass(frozen=True)
class Mark:
    """Where a signer's visible mark goes. Page numbers start at 1; the box is
    in PDF points from the bottom-left corner of the page."""
    field: str
    page: int
    x: float
    y: float
    width: float = 200
    height: float = 60


class SigningClient:
    def __init__(self, base_url, body_code, key, *, transport=None, timeout=30):
        self.body_code, self.key = body_code, key
        self.http = httpx.Client(base_url=base_url.rstrip("/"), transport=transport,
                                 timeout=timeout)

    def _call(self, method, path, payload=None):
        body = None if payload is None else json.dumps(payload, ensure_ascii=False).encode()
        token = sign_request(self.key, issuer=self.body_code, audience=AUDIENCE,
                             method=method, path=path, body=body)
        response = self.http.request(method, path, content=body,
                                     headers={"Authorization": f"Bearer {token}"})
        if response.status_code >= 400:
            try:
                raise SigningError(response.json().get("error", "error"))
            except ValueError:
                raise SigningError("error", str(response.status_code)) from None
        return response.json()

    def info(self):
        return self.http.get("/.well-known/signing.json").json()

    def seal(self):
        return self._call("GET", "/seal")

    def uses(self):
        return self._call("GET", "/uses")["uses"]

    def sign_raw(self, data: bytes, *, document_hash, document, approver, approved_at) -> bytes:
        answer = self._call("POST", "/signatures", {
            "data": base64.b64encode(data).decode(), "document_hash": document_hash,
            "document": document, "approver": approver, "approved_at": approved_at,
            "kind": KIND})
        return base64.b64decode(answer["signature"])


class _RemoteSigner(signers.Signer):
    """A pyHanko signer whose private key is somewhere else."""

    def __init__(self, client: SigningClient, chain_pem: list[str], context: dict):
        certificates = [x509.Certificate.load(pem.unarmor(c.encode())[2]) for c in chain_pem]
        store = SimpleCertificateStore()
        store.register_multiple(certificates[1:])
        super().__init__(
            signing_cert=certificates[0], cert_registry=store,
            signature_mechanism=algos.SignedDigestAlgorithm({"algorithm": "sha256_rsa"}))
        self.client, self.context = client, context

    async def async_sign_raw(self, data: bytes, digest_algorithm: str, dry_run=False) -> bytes:
        if dry_run:
            return bytes(256)
        return await asyncio.to_thread(self.client.sign_raw, data, **self.context)


def prepare(pdf: bytes, marks: list[Mark]) -> bytes:
    """Add one empty signature field per mark. The result is the frozen file."""
    writer = IncrementalPdfFileWriter(io.BytesIO(pdf), strict=False)
    for mark in marks:
        fields.append_signature_field(writer, fields.SigFieldSpec(
            sig_field_name=mark.field, on_page=mark.page - 1,
            box=(int(mark.x), int(mark.y), int(mark.x + mark.width), int(mark.y + mark.height))))
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def sign(pdf: bytes, *, field: str, client: SigningClient, approver: dict, approved_at: str,
         document_hash: str, document: str = "", body_name: str = "", lines=None,
         reason: str = "") -> bytes:
    """Fill one prepared field with the body's seal. ``approver`` is the person
    who authenticated and approved; the mark shows them."""
    chain = client.seal()["chain"]
    signer = _RemoteSigner(client, chain, {
        "document_hash": document_hash, "document": document, "approver": approver,
        "approved_at": approved_at})
    text = "\n".join(lines or [
        f"Firmado por {approver['name']}", body_name,
        "Firma electrónica simple", "%(ts)s"])
    style = TextStampStyle(stamp_text=text, border_width=1, background_opacity=0,
                           text_box_style=TextBoxStyle(font_size=8),
                           timestamp_format="%Y-%m-%d %H:%M UTC")
    metadata = signers.PdfSignatureMetadata(
        field_name=field, md_algorithm="sha256", name=approver["name"],
        reason=reason or "Firma electrónica simple", location=body_name)
    out = io.BytesIO()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        signers.PdfSigner(metadata, signer, stamp_style=style).sign_pdf(
            IncrementalPdfFileWriter(io.BytesIO(pdf), strict=False), output=out)
    return out.getvalue()


def verify(pdf: bytes, root_certificate_pem: str | None = None) -> list[dict]:
    """Check every signature in a PDF. ``intact`` says the signed bytes were not
    changed; ``valid`` says that and that the seal's signature is correct;
    ``trusted`` says the seal chains to the given root."""
    roots = []
    if root_certificate_pem:
        roots = [x509.Certificate.load(pem.unarmor(root_certificate_pem.encode())[2])]
    results = []
    try:
        reader = PdfFileReader(io.BytesIO(pdf), strict=False)
        embedded = list(reader.embedded_signatures)
    except Exception as failure:
        raise SigningError("not_a_pdf", str(failure)[:200]) from failure
    for signature in embedded:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            try:
                status = validate_pdf_signature(
                    signature, ValidationContext(trust_roots=roots, allow_fetching=False))
                certificate = status.signing_cert
                results.append({
                    "field": signature.field_name, "intact": bool(status.intact),
                    "valid": bool(status.intact and status.valid), "trusted": bool(status.trusted) if roots else None,
                    "seal": certificate.subject.native.get("common_name", ""),
                    "seal_fingerprint": certificate.sha256.hex(),
                    "signer": str(signature.sig_object.get("/Name", "")),
                    "signed_at": status.signer_reported_dt.astimezone(dt.timezone.utc)
                    .strftime("%Y-%m-%dT%H:%M:%SZ") if status.signer_reported_dt else None,
                    "changed_after": str(status.modification_level).split(".")[-1]
                    if status.modification_level is not None else None,
                    "kind": KIND})
            except Exception as failure:
                results.append({"field": signature.field_name, "intact": False, "valid": False,
                                "trusted": False, "error": type(failure).__name__})
    return results


def empty_fields(pdf: bytes) -> list[str]:
    reader = PdfFileReader(io.BytesIO(pdf), strict=False)
    return [name for name, value, _ in fields.enumerate_sig_fields(reader, filled_status=False)]
