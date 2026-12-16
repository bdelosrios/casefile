from django.urls import include, path, re_path

from casefiles.api import app
from oauth2_provider import urls as oauth

from companion import pages

# The authorization server lives under /o/ (issuer https://HOST/o); its
# metadata document is also at the root, where RFC 8414 puts it.
oauth_patterns = [
    path("authorize/", pages.Authorize.as_view(), name="authorize"),
    *[p for p in oauth.base_urlpatterns if p.name in ("token", "revoke-token")],
    *[p for p in oauth.metadata_urlpatterns if "authorization-server" in str(p.pattern)],
]

urlpatterns = [
    path("", include("casefiles.urls")),
    path("entrar/", pages.Login.as_view(), name="login"),
    path("o/", include((oauth_patterns, "oauth2_provider"), namespace="oauth2_provider")),
    path("", include(([p for p in oauth.metadata_urlpatterns
                       if "authorization-server" in str(p.pattern)], "oauth2_provider"),
                     namespace="oauth2_metadata")),
    # Anything else is a screen of the application.
    re_path(r"^(?!api/|o/|mcp|static/|connector/|entrar/|healthz|\.well-known/)(?P<path>.*)$", app),
]
