"""Mount the four operations in a Django project: ``path("", include(urls(service)))``."""
from django.http import HttpResponse
from django.urls import path
from django.views.decorators.csrf import csrf_exempt

from .holder import ConnectorService, Reply


def _bearer(request) -> str:
    value = request.headers.get("Authorization", "")
    return value[7:] if value.startswith("Bearer ") else ""


def _send(reply: Reply) -> HttpResponse:
    response = HttpResponse(reply.body, status=reply.status, content_type=reply.content_type)
    for name, value in (reply.headers or {}).items():
        response[name] = value
    return response


def urls(service):
    """``service`` is a ConnectorService, or a function ``(request, uid)`` that
    returns the one that holds that case file (or None when nobody here does)."""
    def common(request):
        return {"ticket": _bearer(request),
                "signature": request.headers.get("X-Member-Signature", "")}

    def run(request, uid, operation, **arguments):
        chosen = service if isinstance(service, ConnectorService) else service(request, uid)
        if chosen is None:
            return _send(Reply.error(404, "not_found"))
        return _send(getattr(chosen, operation)(case_file=uid, **arguments, **common(request)))

    def index(request, uid):
        return run(request, uid, "index")

    @csrf_exempt
    def documents(request, uid):
        if request.method != "POST":
            return _send(Reply.error(405, "method_not_allowed"))
        return run(request, uid, "receive", body=request.body)

    def document(request, uid, document_id):
        return run(request, uid, "document", document=document_id)

    def package(request, uid):
        return run(request, uid, "package")

    return [
        path("connector/case-files/<str:uid>", index),
        path("connector/case-files/<str:uid>/documents", documents),
        path("connector/case-files/<str:uid>/documents/<str:document_id>", document),
        path("connector/case-files/<str:uid>/package", package),
    ]
