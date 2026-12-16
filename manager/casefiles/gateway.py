"""The other services, reached only through their public interfaces."""
from functools import lru_cache

from django.conf import settings

from casefile_connector import load_private_key
from casefile_connector.clients import NodeClient, PeerClient
from casefile_signer import SigningClient
from core.text import Refused


def member_key(body):
    value = settings.MEMBER_KEYS.get(body.code)
    if not value:
        raise Refused("body_without_key", 503)
    return load_private_key(value)


def node(body) -> NodeClient:
    return NodeClient(settings.NODE_URL, body.code, member_key(body))


def peer(body) -> PeerClient:
    return PeerClient(body.code, member_key(body))


def signing(body) -> SigningClient:
    return SigningClient(settings.SIGNING_URL, body.code, member_key(body))


@lru_cache
def node_public_key() -> str:
    import httpx
    return httpx.get(f"{settings.NODE_URL}/.well-known/node.json", timeout=10).json()["public_key"]


@lru_cache
def signing_root() -> str:
    import httpx
    return httpx.get(f"{settings.SIGNING_URL}/.well-known/signing.json",
                     timeout=10).json()["root_certificate"]
