from django.http import JsonResponse
from django.urls import path

from casefile_connector.django import urls as connector_urls
from casefile_connector.holder import ConnectorService

from companion import api as companion

from . import api
from .exchange import ManagerHolder
from .models import CaseFile


def _connector(request, uid):
    """This manager can serve several bodies: the holder is the body that
    holds the case file asked for."""
    case_file = CaseFile.objects.filter(uid=uid).select_related("body").first()
    return ConnectorService(ManagerHolder(case_file.body)) if case_file else None


urlpatterns = [
    path("api/session", api.session),
    path("api/login", api.login_view),
    path("api/logout", api.logout_view),
    path("api/confirm-password", api.confirm_password),
    path("api/case-files", api.case_files),
    path("api/case-files/<str:uid>", api.case_file),
    path("api/case-files/<str:uid>/registers", api.registers),
    path("api/case-files/<str:uid>/documents", api.documents),
    path("api/case-files/<str:uid>/documents/<str:document_uid>/content", api.document_content),
    path("api/case-files/<str:uid>/documents/<str:document_uid>/put-to-signature", api.put_to_signature),
    path("api/case-files/<str:uid>/documents/<str:document_uid>/sign", api.sign),
    path("api/case-files/<str:uid>/documents/<str:document_uid>/withdraw", api.withdraw),
    path("api/case-files/<str:uid>/requests", api.requests_view),
    path("api/case-files/<str:uid>/package", api.package),
    path("api/import", api.import_view),
    path("api/members", api.members),
    path("api/people", api.people),
    path("api/admin/users", api.admin_users),
    path("api/admin/users/<int:user_id>", api.admin_user),
    path("api/admin/units", api.admin_units),
    path("api/case-files/<str:uid>/checklist", companion.checklist),
    path("api/case-files/<str:uid>/documents/<str:document_uid>/proposal/<str:decision>",
         companion.resolve_proposal),
    path("api/connector", companion.my_connector),
    path("api/connector/<int:token_id>/revoke", companion.revoke_my_token),
    path("api/admin/connector", companion.admin_connector),
    path("api/legal-sources", companion.sources),
    path("api/admin/legal-sources/<slug:key>", companion.admin_source),
    path("api/legal-sources/<slug:key>", companion.source),
    path("api/procedures", companion.procedures),
    path("api/admin/procedures", companion.admin_procedures),
    path("api/procedures/<str:code>/versions/<int:number>", companion.procedure_version),
    path("api/procedures/<str:code>/versions/<int:number>/publish", companion.publish),
    path("healthz", lambda request: JsonResponse({"ok": True})),
    *connector_urls(_connector),
]
