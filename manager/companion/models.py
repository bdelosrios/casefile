"""Procedures as knowledge (companion CD2, CD5): the legal text a procedure
comes from, and the procedure written as data, in versions. A draft becomes a
procedure only when an official publishes it."""
from django.db import models

from core.models import Body


class LegalSource(models.Model):
    """A law, decree, ordinance or resolution, as text, with where it was read."""
    body = models.ForeignKey(Body, on_delete=models.CASCADE, related_name="legal_sources")
    key = models.SlugField(max_length=60)
    title = models.CharField(max_length=300)
    citation = models.CharField(max_length=200)
    url = models.URLField(blank=True)
    text = models.TextField()
    added_by = models.JSONField()
    added_at = models.DateTimeField(auto_now_add=True)
    # A deleted source can no longer be quoted. Its text is kept, because the
    # stored versions of procedures that quote it are never changed.
    withdrawn_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = [("body", "key")]

    def public(self, with_text=False):
        out = {"id": self.key, "titulo": self.title, "cita": self.citation, "url": self.url,
               "caracteres": len(self.text), "eliminada": self.withdrawn_at is not None}
        if with_text:
            out["texto"] = self.text
        return out


class Procedure(models.Model):
    body = models.ForeignKey(Body, on_delete=models.CASCADE, related_name="procedures")
    code = models.CharField(max_length=80)
    name = models.CharField(max_length=200)

    class Meta:
        unique_together = [("body", "code")]

    def published(self):
        return self.versions.filter(status="published").order_by("-number").first()


class ProcedureVersion(models.Model):
    procedure = models.ForeignKey(Procedure, on_delete=models.CASCADE, related_name="versions")
    number = models.PositiveIntegerField()
    status = models.CharField(max_length=10, default="draft")   # draft, published
    data = models.JSONField()                                    # the procedure file
    rejected = models.JSONField(default=list)                    # what the citation check removed
    drafted_by = models.JSONField()                              # who or what proposed it
    drafted_at = models.DateTimeField(auto_now_add=True)
    published_by = models.JSONField(null=True, blank=True)
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = [("procedure", "number")]
        ordering = ["-number"]


class ConnectorConfig(models.Model):
    """Whether the body lets its officials connect an AI assistant (D31, D32):
    the administrator decides, and the decision is in the administrator's log."""
    body = models.OneToOneField(Body, on_delete=models.CASCADE, related_name="connector")
    enabled = models.BooleanField(default=False)


class ConnectorToken(models.Model):
    """A connection code of one official. The assistant that presents it acts
    as that person, with that person's units and nothing more. Only its hash
    is kept."""
    user = models.ForeignKey("core.User", on_delete=models.CASCADE, related_name="connector_tokens")
    name = models.CharField(max_length=80)
    token_hash = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_used_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    def public(self):
        return {"id": self.pk, "nombre": self.name, "usuario": self.user.username,
                "creado": self.created_at.isoformat(),
                "ultimo_uso": self.last_used_at and self.last_used_at.isoformat(),
                "revocado": self.revoked_at and self.revoked_at.isoformat()}
