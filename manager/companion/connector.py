"""Who is on the other side of the MCP connector. A connection is always one
official of one body (D31): the assistant gets what that person may see, and
every read is recorded in that person's name with the connector as the way."""
import hashlib
import secrets

from django.utils import timezone

from core.models import User
from core.text import Refused

from .models import ConnectorConfig, ConnectorToken

PREFIX = "cfk_"
VIA = "conector_mcp"


def enabled(body) -> bool:
    config = ConnectorConfig.objects.filter(body=body).first()
    return bool(config and config.enabled)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_token(user, name: str) -> tuple[ConnectorToken, str]:
    """The code is shown once and never stored."""
    if user.role != User.OFFICIAL:
        raise Refused("forbidden", 403)      # an administrator has no case files to offer
    if not enabled(user.body):
        raise Refused("connector_disabled", 403)
    token = PREFIX + secrets.token_urlsafe(32)
    return ConnectorToken.objects.create(user=user, name=name.strip()[:80] or "Asistente",
                                         token_hash=_hash(token)), token


def revoke(token: ConnectorToken):
    if token.revoked_at is None:
        token.revoked_at = timezone.now()
        token.save(update_fields=["revoked_at"])


def user_of(token: str):
    """The official behind a connection code, or None. Checked on every call:
    a revoked code, a deactivated person or a body that switched the connector
    off stops at the next request."""
    if not token.startswith(PREFIX):
        return None
    item = ConnectorToken.objects.select_related("user__body").filter(
        token_hash=_hash(token), revoked_at__isnull=True).first()
    if item is None or not usable(item.user):
        return None
    ConnectorToken.objects.filter(pk=item.pk).update(last_used_at=timezone.now())
    return item.user


def usable(user) -> bool:
    return bool(user and user.is_active and user.role == User.OFFICIAL and enabled(user.body))
