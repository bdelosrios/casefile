import base64
import datetime as dt
import hashlib

from cryptography import x509
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
from django.conf import settings
from django.db import transaction

from casefile_format.hashing import GENESIS, chain_hash

from .models import Authority, KeyUse, Seal

PEM = serialization.Encoding.PEM
KIND = "simple"  # this service never issues anything else


def _fernet() -> Fernet:
    secret = settings.SIGNING_MASTER_KEY
    if not secret:
        if not settings.DEV_KEYS:
            raise RuntimeError("SIGNING_MASTER_KEY is required")
        secret = "development-only"
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest()))


def _store(key) -> bytes:
    return _fernet().encrypt(key.private_bytes(PEM, serialization.PrivateFormat.PKCS8,
                                               serialization.NoEncryption()))


def _load(blob):
    return serialization.load_pem_private_key(_fernet().decrypt(bytes(blob)), password=None)


def _name(common_name, organization):
    return x509.Name([x509.NameAttribute(NameOID.COUNTRY_NAME, "CL"),
                      x509.NameAttribute(NameOID.ORGANIZATION_NAME, organization),
                      x509.NameAttribute(NameOID.COMMON_NAME, common_name)])


def _certificate(*, subject, issuer, public_key, signing_key, days, ca, path_length=None,
                 issuer_public_key=None):
    now = dt.datetime.now(dt.timezone.utc)
    builder = (x509.CertificateBuilder().subject_name(subject).issuer_name(issuer)
               .public_key(public_key).serial_number(x509.random_serial_number())
               .not_valid_before(now - dt.timedelta(minutes=5))
               .not_valid_after(now + dt.timedelta(days=days))
               .add_extension(x509.BasicConstraints(ca=ca, path_length=path_length), critical=True)
               .add_extension(x509.SubjectKeyIdentifier.from_public_key(public_key), critical=False)
               .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(
                   issuer_public_key or signing_key.public_key()), critical=False))
    usage = dict(digital_signature=not ca, content_commitment=not ca, key_encipherment=False,
                 data_encipherment=False, key_agreement=False, key_cert_sign=ca, crl_sign=ca,
                 encipher_only=False, decipher_only=False)
    builder = builder.add_extension(x509.KeyUsage(**usage), critical=True)
    return builder.sign(signing_key, hashes.SHA256())


@transaction.atomic
def authority():
    """Return (root certificate, issuing certificate, issuing key), creating the
    authority the first time."""
    existing = {a.kind: a for a in Authority.objects.select_for_update()}
    if "root" not in existing:
        organization = "Prototipo de expediente electrónico (firma simple, sin valor de firma avanzada)"
        root_key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
        root_name = _name("Autoridad raíz del prototipo", organization)
        root = _certificate(subject=root_name, issuer=root_name, public_key=root_key.public_key(),
                            signing_key=root_key, days=3650, ca=True, path_length=1)
        issuing_key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
        issuing = _certificate(subject=_name("Autoridad emisora de sellos del prototipo", organization),
                               issuer=root_name, public_key=issuing_key.public_key(),
                               signing_key=root_key, days=1825, ca=True, path_length=0)
        for kind, certificate, key in (("root", root, root_key), ("issuing", issuing, issuing_key)):
            existing[kind] = Authority.objects.create(
                kind=kind, certificate=certificate.public_bytes(PEM).decode(),
                encrypted_key=_store(key))
    return (existing["root"].certificate, existing["issuing"].certificate,
            _load(existing["issuing"].encrypted_key))


def issue_seal(*, body_code, body_name, member_key) -> Seal:
    root_pem, issuing_pem, issuing_key = authority()
    issuing = x509.load_pem_x509_certificate(issuing_pem.encode())
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    certificate = _certificate(
        subject=_name(f"Sello de {body_name}", f"{body_name} ({body_code})"),
        issuer=issuing.subject, public_key=key.public_key(), signing_key=issuing_key,
        days=365, ca=False)
    seal, _ = Seal.objects.update_or_create(body_code=body_code, defaults={
        "body_name": body_name, "member_key": member_key,
        "certificate": certificate.public_bytes(PEM).decode(), "encrypted_key": _store(key),
        "expires_at": certificate.not_valid_after_utc, "revoked_at": None})
    return seal


def chain_pem(seal: Seal) -> list[str]:
    root, issuing, _ = authority()
    return [seal.certificate, issuing, root]


def now_text() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


@transaction.atomic
def sign(seal: Seal, *, data: bytes, document_hash: str, document: str, approver: dict,
         approved_at: str) -> bytes:
    """Record the use, then sign. No record, no signature."""
    last = KeyUse.objects.select_for_update().order_by("-n").first()
    use = KeyUse(n=(last.n + 1) if last else 1, body_code=seal.body_code, document=document,
                 document_hash=document_hash, approver=approver, approved_at=approved_at,
                 at=now_text(), previous_hash=last.hash if last else GENESIS)
    use.hash = chain_hash({**use.body(), "hash_anterior": use.previous_hash})
    use.save()
    return _load(seal.encrypted_key).sign(data, padding.PKCS1v15(), hashes.SHA256())
