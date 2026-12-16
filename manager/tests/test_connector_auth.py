"""The connector's two ways in: a connection code and OAuth. Both end in one
official, and both stop when the person or the body is switched off.

The OAuth flow is run as Claude Code performs it (client ID metadata document,
PKCE, resource indicator, localhost callback on a random port), with the
client's document served by a stand-in instead of fetched from the internet."""
import base64
import hashlib
import secrets
from urllib.parse import parse_qs, urlencode, urlparse

import pytest

from companion import connector
from companion.mcp_server import Verifier, resource_url
from companion.models import ConnectorConfig
from core.text import Refused

CLIENT = "https://claude.ai/oauth/claude-code-client-metadata"
DOCUMENT = {"client_id": CLIENT, "client_name": "Claude Code",
            "redirect_uris": ["http://localhost/callback", "http://127.0.0.1/callback"],
            "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"],
            "token_endpoint_auth_method": "none"}


class Fetcher:
    def fetch(self, client_id):
        from oauth2_provider.cimd import CIMDError
        if client_id != CLIENT:
            raise CIMDError("unknown")
        return dict(DOCUMENT), 300


@pytest.fixture
def on(town, settings):
    ConnectorConfig.objects.create(body=town.body, enabled=True)
    settings.OAUTH2_PROVIDER = {**settings.OAUTH2_PROVIDER,
                                "CIMD_METADATA_FETCHER": "tests.test_connector_auth.Fetcher"}
    return town


def verify(token):
    return Verifier()._verify(token)


def test_connection_code(on):
    with pytest.raises(Refused):
        connector.create_token(on.admin, "x")
    item, code = connector.create_token(on.carla, "Asistente")
    assert code not in str(item.__dict__)                      # only the hash is kept
    access = verify(code)
    assert access.subject == str(on.carla.pk) and access.resource == resource_url()
    assert verify("cfk_" + "x" * 43) is None and verify("otra-cosa") is None
    on.carla.is_active = False
    on.carla.save()
    assert verify(code) is None
    on.carla.is_active = True
    on.carla.save()
    ConnectorConfig.objects.update(enabled=False)
    assert verify(code) is None
    ConnectorConfig.objects.update(enabled=True)
    connector.revoke(item)
    assert verify(code) is None


def test_metadata_says_what_claude_needs(on, client):
    for path in ("/.well-known/oauth-authorization-server/o",
                 "/o/.well-known/oauth-authorization-server"):
        data = client.get(path).json()
        assert data["issuer"] == "http://testserver/o", path
        assert data["authorization_endpoint"] == "http://testserver/o/authorize/"
        assert data["token_endpoint"] == "http://testserver/o/token/"
        assert data["code_challenge_methods_supported"] == ["S256"]
        assert data["client_id_metadata_document_supported"] is True
        assert "none" in data["token_endpoint_auth_methods_supported"]
        assert data["authorization_response_iss_parameter_supported"] is True


def authorize(client, user, *, resource=None, port=53124, allow=True):
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()) \
        .rstrip(b"=").decode()
    redirect = f"http://localhost:{port}/callback"
    query = {"response_type": "code", "client_id": CLIENT, "redirect_uri": redirect,
             "scope": "casefile", "state": "abc", "code_challenge": challenge,
             "code_challenge_method": "S256", "resource": resource or resource_url()}
    url = "/o/authorize/?" + urlencode(query)
    first = client.get(url)
    assert first.status_code == 302 and first["Location"].startswith("/entrar/")   # sign in first
    client.force_login(user)
    page = client.get(url)
    answer = client.post(url, {**query, **({"allow": "Autorizar"} if allow else {})})
    return page, answer, verifier, redirect


def test_oauth_flow_as_claude_code_does_it(on, client):
    page, answer, verifier, redirect = authorize(client, on.carla)
    html = page.content.decode()
    assert page.status_code == 200 and "Conectar un asistente" in html
    assert "claude.ai" in html and "localhost:53124" in html and "Carla Méndez" in html
    assert answer.status_code == 302, answer.content[:300]
    back = urlparse(answer["Location"])
    params = parse_qs(back.query)
    assert f"{back.scheme}://{back.netloc}{back.path}" == redirect
    assert params["state"] == ["abc"] and params["iss"] == ["http://testserver/o"]

    form = {"grant_type": "authorization_code", "code": params["code"][0],
            "redirect_uri": redirect, "client_id": CLIENT, "code_verifier": verifier,
            "resource": resource_url()}
    client.logout()
    wrong = client.post("/o/token/", {**form, "code_verifier": "x" * 50})
    assert wrong.status_code == 400
    page, answer, verifier, redirect = authorize(client, on.carla)      # a code is used once
    form.update(code=parse_qs(urlparse(answer["Location"]).query)["code"][0],
                code_verifier=verifier)
    client.logout()
    token = client.post("/o/token/", form).json()
    assert token["token_type"] == "Bearer" and token["refresh_token"] and token["expires_in"] == 3600

    access = verify(token["access_token"])
    assert access.subject == str(on.carla.pk) and access.resource == resource_url()
    assert access.client_id == CLIENT

    renewed = client.post("/o/token/", {"grant_type": "refresh_token", "client_id": CLIENT,
                                        "refresh_token": token["refresh_token"],
                                        "resource": resource_url()}).json()
    assert renewed["refresh_token"] != token["refresh_token"]
    assert verify(renewed["access_token"]).subject == str(on.carla.pk)
    dead = client.post("/o/token/", {"grant_type": "refresh_token", "client_id": CLIENT,
                                     "refresh_token": token["refresh_token"]})
    assert dead.status_code == 400 and dead.json()["error"] == "invalid_grant"

    ConnectorConfig.objects.update(enabled=False)         # the administrator switches it off
    assert verify(renewed["access_token"]) is None


def test_token_for_another_resource_is_not_ours(on, client):
    _, answer, verifier, redirect = authorize(client, on.carla, resource="http://otro.example/mcp")
    if answer.status_code != 302 or "code=" not in answer["Location"]:
        return                                            # refused at the door: also fine
    code = parse_qs(urlparse(answer["Location"]).query)["code"][0]
    token = client.post("/o/token/", {
        "grant_type": "authorization_code", "code": code, "redirect_uri": redirect,
        "client_id": CLIENT, "code_verifier": verifier,
        "resource": "http://otro.example/mcp"}).json()
    if "access_token" in token:
        assert verify(token["access_token"]).resource != resource_url()


def test_administrator_gets_no_code(on, client):
    page, answer, _, _ = authorize(client, on.admin)
    assert "no puede conectar asistentes" in page.content.decode()
    assert "code=" not in answer.get("Location", "") and "access_denied" in answer["Location"]


def test_cancel_and_unknown_clients(on, client):
    _, answer, _, _ = authorize(client, on.carla, allow=False)
    assert "access_denied" in answer["Location"]
    client.force_login(on.carla)
    for client_id in ("https://evil.example/client.json", "no-such-client"):
        refused = client.get("/o/authorize/?" + urlencode({
            "response_type": "code", "client_id": client_id, "code_challenge": "x" * 43,
            "code_challenge_method": "S256", "redirect_uri": "http://localhost:1/callback"}))
        assert refused.status_code == 400, client_id
    hostile = client.get("/o/authorize/?" + urlencode({
        "response_type": "code", "client_id": CLIENT, "code_challenge": "x" * 43,
        "code_challenge_method": "S256", "redirect_uri": "https://evil.example/callback"}))
    assert hostile.status_code == 400
