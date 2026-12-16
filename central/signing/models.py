"""The signing service: one seal per body (prototype D26). Keys never leave
this service (invariant 6); what leaves is a signature over a hash."""
from django.db import models


class Authority(models.Model):
    """The project's own certificate authority: a root and an issuing
    certificate. It vouches for a simple electronic signature and nothing more."""
    kind = models.CharField(max_length=10, unique=True)  # root, issuing
    certificate = models.TextField()
    encrypted_key = models.BinaryField()


class Seal(models.Model):
    body_code = models.CharField(max_length=40, unique=True)
    body_name = models.CharField(max_length=200)
    member_key = models.CharField(max_length=64)   # public key of the body's system
    certificate = models.TextField()
    encrypted_key = models.BinaryField()
    issued_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True)


class KeyUse(models.Model):
    """Every use of a seal: what was signed, who approved it, who asked."""
    n = models.PositiveIntegerField(unique=True)
    body_code = models.CharField(max_length=40, db_index=True)
    document = models.CharField(max_length=80, blank=True)
    document_hash = models.CharField(max_length=64)
    approver = models.JSONField()
    approved_at = models.CharField(max_length=32)
    at = models.CharField(max_length=32)
    previous_hash = models.CharField(max_length=64)
    hash = models.CharField(max_length=64)

    FIELDS = ("n", "body_code", "document", "document_hash", "approver", "approved_at", "at")

    def body(self):
        return {name: getattr(self, name) for name in self.FIELDS}
