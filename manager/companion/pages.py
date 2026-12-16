"""The two pages a person sees when connecting an assistant with OAuth: the
sign-in and the consent. The consent names the host that identifies the
application and the host the person returns to, not the name the application
gives itself."""
from urllib.parse import urlparse

from django.contrib.auth.views import LoginView
from oauth2_provider.views import AuthorizationView

from . import connector


class Login(LoginView):
    template_name = "registration/login.html"
    redirect_authenticated_user = False


class Authorize(AuthorizationView):
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        client_id = self.request.GET.get("client_id") or self.request.POST.get("client_id", "")
        redirect = self.request.GET.get("redirect_uri") or self.request.POST.get("redirect_uri", "")
        context["client_host"] = urlparse(client_id).netloc or client_id
        context["redirect_host"] = urlparse(redirect).netloc
        context["may_connect"] = connector.usable(self.request.user)
        return context

    def form_valid(self, form):
        # An administrator, or an official of a body with the connector off,
        # gets no code even by posting the form by hand.
        if not connector.usable(self.request.user):
            form.cleaned_data["allow"] = False
        return super().form_valid(form)
