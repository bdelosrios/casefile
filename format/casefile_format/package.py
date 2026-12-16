"""Writing and reading a package: one archive per case file.

    expediente.json            metadata of the case file
    indice.json                the electronic index
    documentos/<id>.<ext>      the files
    documentos/<id>.json       metadata of each document
    firmas/<id>.json           signatures of each signed document
    registros/trazabilidad.jsonl
    registros/accesos.jsonl
    registros/actos.jsonl
    manifest.json              hash of every file above, sealed by the holder
"""
import base64
import io
import json
import zipfile
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

from . import FORMAT_VERSION
from .hashing import canonical, sha256_hex

MANIFEST = "manifest.json"
REGISTERS = {
    "registros/trazabilidad.jsonl": "registro_trazabilidad",
    "registros/accesos.jsonl": "registro_accesos",
    "registros/actos.jsonl": "registro_actos",
}


def dump_json(value) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def dump_jsonl(entries) -> bytes:
    return "".join(
        json.dumps(e, ensure_ascii=False, sort_keys=True) + "\n" for e in entries
    ).encode("utf-8")


def public_key_b64(key: Ed25519PrivateKey) -> str:
    raw = key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    return base64.b64encode(raw).decode()


def seal_manifest(manifest: dict, key: Ed25519PrivateKey) -> dict:
    body = {k: v for k, v in manifest.items() if k != "sello"}
    signature = key.sign(canonical(body))
    return {
        **body,
        "sello": {
            "algoritmo": "Ed25519",
            "clave_publica": public_key_b64(key),
            "firma": base64.b64encode(signature).decode(),
        },
    }


def verify_seal(manifest: dict) -> bool:
    seal = manifest.get("sello")
    if not seal:
        return False
    body = {k: v for k, v in manifest.items() if k != "sello"}
    try:
        key = Ed25519PublicKey.from_public_bytes(base64.b64decode(seal["clave_publica"]))
        key.verify(base64.b64decode(seal["firma"]), canonical(body))
        return True
    except Exception:
        return False


def build(files: dict[str, bytes], *, case_file: str, holder: dict, generated_at: str,
          key: Ed25519PrivateKey | None = None) -> bytes:
    """Return the bytes of a package. ``files`` maps each path to its content,
    without the manifest, which is computed here."""
    manifest = {
        "formato": FORMAT_VERSION,
        "expediente": case_file,
        "titular": holder,
        "generado_en": generated_at,
        "archivos": {path: sha256_hex(data) for path, data in sorted(files.items())},
    }
    if key is not None:
        manifest = seal_manifest(manifest, key)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for path, data in sorted(files.items()):
            archive.writestr(zipfile.ZipInfo(path, date_time=(1980, 1, 1, 0, 0, 0)), data)
        archive.writestr(
            zipfile.ZipInfo(MANIFEST, date_time=(1980, 1, 1, 0, 0, 0)), dump_json(manifest)
        )
    return buffer.getvalue()


def read(source) -> dict[str, bytes]:
    """Read a package from a path, bytes or a directory into ``{path: bytes}``."""
    if isinstance(source, (str, Path)) and Path(source).is_dir():
        root = Path(source)
        return {
            p.relative_to(root).as_posix(): p.read_bytes()
            for p in sorted(root.rglob("*"))
            if p.is_file()
        }
    handle = io.BytesIO(source) if isinstance(source, (bytes, bytearray)) else source
    with zipfile.ZipFile(handle) as archive:
        return {
            info.filename: archive.read(info)
            for info in archive.infolist()
            if not info.is_dir()
        }
