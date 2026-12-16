"""The node's own keys. Read from the environment; invented when absent, which
is only acceptable in tests and development."""
import hashlib
import hmac
from functools import lru_cache

from django.conf import settings

from casefile_connector import generate_key, load_private_key, public_b64


@lru_cache
def node_key():
    if settings.NODE_PRIVATE_KEY:
        return load_private_key(settings.NODE_PRIVATE_KEY)
    if not settings.DEV_KEYS:
        raise RuntimeError("NODE_PRIVATE_KEY is required")
    return generate_key()


def node_public_key() -> str:
    return public_b64(node_key())


@lru_cache
def _pseudonym_key() -> bytes:
    if settings.NODE_PSEUDONYM_KEY:
        return settings.NODE_PSEUDONYM_KEY.encode()
    if not settings.DEV_KEYS:
        raise RuntimeError("NODE_PSEUDONYM_KEY is required")
    return b"development-only"


def pseudonym(person_identifier: str) -> str:
    """Keyed hash of a person's identifier (D27). The key is the whole
    protection: identifiers are short enough to enumerate without it."""
    normalized = "".join(person_identifier.split()).upper().replace(".", "")
    return hmac.new(_pseudonym_key(), normalized.encode(), hashlib.sha256).hexdigest()
