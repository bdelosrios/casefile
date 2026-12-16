"""Hashes of the format. None of this is in the State's guide: it is ours.

Rules, which a system in any language can reproduce:

- The hash of a file is the SHA-256 of its bytes, in lowercase hexadecimal.
- The canonical form of a JSON value is UTF-8, keys sorted, no spaces, and
  non-ASCII characters written as they are.
- A register entry carries ``hash_anterior``, the hash of the entry before it
  (64 zeros for the first), and ``hash``, the SHA-256 of the canonical form of
  the entry without its own ``hash`` key. Removing or altering an entry breaks
  every hash after it.
"""
import hashlib
import json

GENESIS = "0" * 64


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical(value) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


def chain_hash(entry: dict) -> str:
    """Hash of a register entry. ``entry`` must already hold ``hash_anterior``."""
    body = {k: v for k, v in entry.items() if k != "hash"}
    return sha256_hex(canonical(body))


def chain(entries: list[dict]) -> list[dict]:
    """Return the entries numbered and chained, in order."""
    out, previous = [], GENESIS
    for number, entry in enumerate(entries, start=1):
        item = {**entry, "n": number, "hash_anterior": previous}
        item["hash"] = chain_hash(item)
        previous = item["hash"]
        out.append(item)
    return out
