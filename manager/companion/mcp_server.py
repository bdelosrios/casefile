"""The MCP connector (prototype D29, D31; companion CD3). An official connects
their own AI assistant to the manager. The assistant can read the legal
sources, propose a procedure, and read the case files of that official's
units. It cannot publish a procedure, sign, or change a case file: what it
writes enters as a proposal that a person accepts or discards.

Nothing here calls a model. The model is on the other side, chosen and paid by
whoever connects it."""
import json
from functools import wraps
from pathlib import Path

from asgiref.sync import sync_to_async
from django.conf import settings
from mcp.server import MCPServer
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken
from mcp.server.auth.settings import AuthSettings
from mcp.server.transport_security import TransportSecuritySettings

from casefiles import services as casefiles
from casefiles.models import CaseFile
from core.models import User
from core.text import Refused, t

from . import connector, notes, services
from .models import LegalSource, Procedure

SCOPE = "casefile"


class Verifier:
    """Accepts a connection code of an official or an access token issued by
    this manager's authorization server. Both resolve to one person."""

    async def verify_token(self, token: str) -> AccessToken | None:
        return await sync_to_async(self._verify, thread_sensitive=True)(token)

    def _verify(self, token):
        user = connector.user_of(token)
        client, expires, resource = "codigo-de-conexion", None, None
        if user is None:
            found = oauth_user(token)
            if found is None:
                return None
            user, client, expires, resource = found
        return AccessToken(token=token, client_id=client, scopes=[SCOPE], expires_at=expires,
                           subject=str(user.pk), resource=resource or resource_url())


def oauth_user(token):
    """Replaced when the authorization server is installed (see oauth.py)."""
    from . import oauth
    return oauth.user_of(token)


def resource_url() -> str:
    return settings.PUBLIC_URL.rstrip("/") + "/mcp"


def current_user() -> User:
    token = get_access_token()
    user = User.objects.select_related("body").filter(pk=token.subject).first() if token else None
    if not connector.usable(user):
        raise Refused("token_invalid", 401)
    return user


def tool(server, name):
    """Register a tool: its description comes from the locale file, it runs as
    the connected official, and a refusal reaches the assistant in Spanish."""
    def decorate(function):
        @wraps(function)
        async def wrapper(*args, **kwargs):
            def run():
                try:
                    return function(current_user(), *args, **kwargs)
                except Refused as refusal:
                    return {"error": refusal.code, "mensaje": refusal.message,
                            "detalle": refusal.detail}
            return await sync_to_async(run, thread_sensitive=True)()
        # The assistant sees the function without the user, who comes from the connection.
        import inspect
        signature = inspect.signature(function)
        wrapper.__signature__ = signature.replace(
            parameters=list(signature.parameters.values())[1:])
        wrapper.__annotations__ = {k: v for k, v in function.__annotations__.items() if k != "user"}
        server.add_tool(wrapper, name=name, title=t(f"mcp.{name}.title"),
                        description=t(f"mcp.{name}.description"))
        return function
    return decorate


def _case_file(user, uid) -> CaseFile:
    case_file = CaseFile.objects.filter(uid=uid, body=user.body).select_related("unit").first()
    if case_file is None:
        raise Refused("not_found", 404)
    return case_file


def build() -> MCPServer:
    public = settings.PUBLIC_URL.rstrip("/")
    server = MCPServer(
        name="casefile-manager", title=t("mcp.server.title"),
        instructions=t("mcp.server.instructions"),
        token_verifier=Verifier(),
        auth=AuthSettings(issuer_url=public + "/o", resource_server_url=public + "/mcp",
                          required_scopes=[SCOPE], validate_token_resource=True))

    @tool(server, "procedure_format")
    def procedure_format(user) -> dict:
        path = Path(__file__).parent / "schemas" / "procedimiento.schema.json"
        return json.loads(path.read_text("utf-8"))

    @tool(server, "list_legal_sources")
    def list_legal_sources(user) -> dict:
        return {"fuentes": [s.public() for s in
                            LegalSource.objects.filter(body=user.body, withdrawn_at=None)]}

    @tool(server, "read_legal_source")
    def read_legal_source(user, source_id: str) -> dict:
        source = LegalSource.objects.filter(body=user.body, key=source_id).first()
        if source is None:
            raise Refused("not_found", 404)
        return source.public(with_text=True)

    @tool(server, "add_legal_source")
    def add_legal_source(user, source_id: str, title: str, citation: str, text: str,
                         url: str = "") -> dict:
        if LegalSource.objects.filter(body=user.body, key=source_id).exists():
            raise Refused("already_exists", 409)   # a source that procedures quote is not replaced from here
        return services.add_source(user.body, _machine(user), key=source_id, title=title,
                                   citation=citation, text=text, url=url).public()

    @tool(server, "propose_procedure")
    def propose_procedure(user, procedure: dict) -> dict:
        version = services.propose(user.body, _machine(user), procedure)
        return {**services.version_json(version), "aviso": t("mcp.draft_notice")}

    @tool(server, "list_procedures")
    def list_procedures(user) -> dict:
        out = []
        for procedure in Procedure.objects.filter(body=user.body):
            published = procedure.published()
            out.append({"codigo": procedure.code, "nombre": procedure.name,
                        "version_publicada": published.number if published else None,
                        "borradores": [v.number for v in procedure.versions.filter(status="draft")]})
        return {"procedimientos": out}

    @tool(server, "get_procedure")
    def get_procedure(user, code: str, version: int = 0) -> dict:
        procedure = Procedure.objects.filter(body=user.body, code=code).first()
        found = procedure and (procedure.versions.filter(number=version).first() if version
                               else procedure.published() or procedure.versions.first())
        if not found:
            raise Refused("not_found", 404)
        return services.version_json(found)

    @tool(server, "list_case_files")
    def list_case_files(user) -> dict:
        items = CaseFile.objects.filter(body=user.body, unit__in=user.units.all()) \
            .select_related("unit").order_by("-id")[:100]
        return {"expedientes": [_summary(c) for c in items]}

    @tool(server, "get_case_file")
    def get_case_file(user, case_file_uid: str, purpose: str) -> dict:
        case_file = _case_file(user, case_file_uid)
        allowed = casefiles.can_work(user, case_file)
        if not purpose.strip():
            raise Refused("purpose_required")
        casefiles.record_access(case_file, user.actor(), purpose=purpose, via=connector.VIA,
                                allowed=allowed)
        casefiles.require_work(user, case_file)
        documents = case_file.documents.select_related("index_entry").order_by("index_entry__number")
        return {**_summary(case_file),
                "documentos": [{"uid": d.uid, "numero": d.index_entry.number, "tipo": d.type,
                                "titulo": d.title, "estado": d.state, "origen": d.origin,
                                "firma_requerida": d.required_signature,
                                "propuesto_por_maquina": d.proposed} for d in documents],
                "requisitos": services.checklist(case_file)}

    @tool(server, "read_document")
    def read_document(user, case_file_uid: str, document_uid: str, purpose: str) -> dict:
        case_file = _case_file(user, case_file_uid)
        document = case_file.documents.filter(uid=document_uid).first()
        if document is None:
            raise Refused("not_found", 404)
        text = services.document_text(case_file, document, user, purpose=purpose,
                                      via=connector.VIA)
        return {"uid": document.uid, "titulo": document.title, "tipo": document.type,
                "estado": document.state, "texto": text,
                "aviso": "" if text.strip() else t("mcp.no_text")}

    @tool(server, "propose_note")
    def propose_note(user, case_file_uid: str, title: str, text: str) -> dict:
        case_file = _case_file(user, case_file_uid)
        casefiles.require_work(user, case_file)
        if not title.strip() or len(text.strip()) < 20:
            raise Refused("bad_request")
        document = casefiles.add_document(
            case_file, user, data=notes.pdf(title, text, user.full_name), title=title[:300],
            type="nota_propuesta", origin="maquina", proposed=True)
        return {"uid": document.uid, "estado": document.state, "propuesto_por_maquina": True,
                "aviso": t("mcp.proposal_notice")}

    return server


def _machine(user) -> dict:
    """Who proposed: the assistant, on behalf of the official who connected it."""
    return {"tipo": "maquina", "identificador": f"asistente-de-{user.person_id}",
            "nombre": t("mcp.assistant_of", name=user.full_name), "organismo": user.body.code}


def _summary(case_file) -> dict:
    return {"uid": case_file.uid, "iuie": case_file.iuie, "materia": case_file.subject,
            "procedimiento": {"codigo": case_file.procedure_code,
                              "nombre": case_file.procedure_name},
            "unidad": case_file.unit.name, "estado": case_file.status,
            "creado": case_file.created_at, "concierne_a": casefiles.concern_of(case_file)}


def asgi_app():
    """The connector as an ASGI application, mounted at /mcp by manager.asgi."""
    from urllib.parse import urlparse
    public = urlparse(settings.PUBLIC_URL)
    hosts = sorted({public.netloc, *settings.ALLOWED_HOSTS,
                    *(f"{h}:*" for h in settings.ALLOWED_HOSTS)})
    return build().streamable_http_app(
        streamable_http_path="/mcp", stateless_http=True, json_response=True,
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True, allowed_hosts=hosts,
            # Claude's own clients send their origin; a browser page elsewhere is refused.
            allowed_origins=[f"{public.scheme}://{public.netloc}", "https://claude.ai",
                             "https://claude.com", *settings.MCP_ALLOWED_ORIGINS]))
