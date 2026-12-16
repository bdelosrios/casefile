"""ASGI entry: Django for everything, and the MCP connector at /mcp with its
protected-resource metadata. One process, one address, one database."""
import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "manager.settings")
django_app = get_asgi_application()

from companion.mcp_server import asgi_app  # noqa: E402  (needs Django loaded)

mcp_app = asgi_app()
MCP_PATHS = ("/mcp", "/.well-known/oauth-protected-resource")


async def application(scope, receive, send):
    if scope["type"] == "lifespan":
        return await mcp_app(scope, receive, send)      # starts the connector's session manager
    if scope["type"] == "http" and scope["path"].startswith(MCP_PATHS):
        return await mcp_app(scope, receive, send)
    return await django_app(scope, receive, send)
