"""Access tokens issued by the manager's own authorization server
(django-oauth-toolkit). Kept apart so that the connector works with
connection codes alone when the authorization server is not installed."""
from django.apps import apps
from django.utils import timezone

from . import connector


def user_of(token: str):
    if not apps.is_installed("oauth2_provider"):
        return None
    from oauth2_provider.models import get_access_token_model
    import hashlib
    model = get_access_token_model()
    checksum = hashlib.sha256(token.encode()).hexdigest()
    item = model.objects.select_related("user__body", "application").filter(
        token_checksum=checksum).first()
    if item is None or item.user is None or item.expires <= timezone.now():
        return None
    if "casefile" not in item.scope.split() or not connector.usable(item.user):
        return None
    # The token counts only for the resource it was asked for (RFC 8707).
    from .mcp_server import resource_url
    resource = resource_url() if resource_url() in (item.resource or []) else "urn:casefile:none"
    return item.user, item.application.client_id if item.application else "oauth", \
        int(item.expires.timestamp()), resource
