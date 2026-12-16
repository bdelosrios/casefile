"""What the node holds: the index, the grants and the trace. Never a document
(ADR 0002; central custody is planned and not built, prototype D38)."""
from django.db import models


class Member(models.Model):
    """A system of a public body connected to the node."""
    code = models.CharField(max_length=40, unique=True)
    name = models.CharField(max_length=200)
    system_name = models.CharField(max_length=200, blank=True)
    connector_url = models.URLField(blank=True)
    public_key = models.CharField(max_length=64)
    active = models.BooleanField(default=True)
    joined_at = models.DateTimeField(auto_now_add=True)

    def public(self):
        return {"code": self.code, "name": self.name, "system": self.system_name,
                "connector_url": self.connector_url, "public_key": self.public_key}


class CaseFileRecord(models.Model):
    uid = models.CharField(max_length=80, unique=True)
    iuie = models.CharField(max_length=120, blank=True)
    holder = models.ForeignKey(Member, on_delete=models.PROTECT, related_name="case_files")
    procedure_code = models.CharField(max_length=80, blank=True)
    procedure_name = models.CharField(max_length=200, blank=True)
    index_hash = models.CharField(max_length=64)
    entries = models.PositiveIntegerField(default=0)
    registered_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class DocumentRecord(models.Model):
    case_file = models.ForeignKey(CaseFileRecord, on_delete=models.CASCADE, related_name="documents")
    uid = models.CharField(max_length=80, unique=True)
    file_hash = models.CharField(max_length=64)
    type = models.CharField(max_length=80, blank=True)
    state = models.CharField(max_length=20, blank=True)


class Anchor(models.Model):
    """The heads of the holder's registers each time it updated the node. A
    holder that later rewrites its own chain no longer matches them (D23)."""
    case_file = models.ForeignKey(CaseFileRecord, on_delete=models.CASCADE, related_name="anchors")
    index_hash = models.CharField(max_length=64)
    trace_head = models.CharField(max_length=64)
    access_head = models.CharField(max_length=64)
    at = models.DateTimeField(auto_now_add=True)


class ConcernLink(models.Model):
    """Whom a case file or a document concerns, by pseudonym: a keyed hash of
    the person's identifier. The identifier itself is never stored (D27)."""
    case_file = models.ForeignKey(CaseFileRecord, on_delete=models.CASCADE, related_name="concerns")
    document = models.ForeignKey(DocumentRecord, null=True, blank=True, on_delete=models.CASCADE,
                                 related_name="concerns")
    pseudonym = models.CharField(max_length=64, db_index=True)
    relation = models.CharField(max_length=20)  # for, on_behalf_of, signed_by


class Resident(models.Model):
    """An account for the resident view. Invented people in the prototype."""
    pseudonym = models.CharField(max_length=64, unique=True)
    name = models.CharField(max_length=200)
    password = models.CharField(max_length=200)


class Grant(models.Model):
    case_file = models.ForeignKey(CaseFileRecord, on_delete=models.CASCADE, related_name="grants")
    grantee = models.ForeignKey(Member, on_delete=models.PROTECT)
    scopes = models.JSONField(default=list)
    procedure = models.CharField(max_length=80, blank=True)
    purpose = models.CharField(max_length=300)
    granted_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    def public(self):
        return {"id": self.pk, "grantee": self.grantee.code, "scopes": self.scopes,
                "purpose": self.purpose, "procedure": self.procedure,
                "expires_at": self.expires_at and self.expires_at.isoformat(),
                "revoked": self.revoked_at is not None}


class ExchangeRequest(models.Model):
    """One body asks another for something on a case file (D22)."""
    case_file = models.ForeignKey(CaseFileRecord, on_delete=models.CASCADE, related_name="requests")
    asking = models.ForeignKey(Member, on_delete=models.PROTECT, related_name="requests_made")
    asked = models.ForeignKey(Member, on_delete=models.PROTECT, related_name="requests_received")
    grant = models.OneToOneField(Grant, on_delete=models.PROTECT)
    what = models.CharField(max_length=500)
    purpose = models.CharField(max_length=300)
    official = models.JSONField(default=dict)
    status = models.CharField(max_length=12, default="open")  # open, answered, withdrawn
    answer_document = models.CharField(max_length=80, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    answered_at = models.DateTimeField(null=True, blank=True)

    def public(self):
        return {
            "id": self.pk, "case_file": self.case_file.uid,
            "procedure": {"code": self.case_file.procedure_code,
                          "name": self.case_file.procedure_name},
            "asking": self.asking.public(), "asked": self.asked.public(),
            "what": self.what, "purpose": self.purpose, "official": self.official,
            "status": self.status, "answer_document": self.answer_document,
            "created_at": self.created_at.isoformat(),
            "answered_at": self.answered_at and self.answered_at.isoformat()}


class TraceRecord(models.Model):
    """The node's trace: one chained entry per exchange, written before the
    ticket is issued. Fields follow DS 12 of 2023, art. 9 [UNVERIFIED]."""
    n = models.PositiveIntegerField(unique=True)
    case_file_uid = models.CharField(max_length=80, db_index=True)
    action = models.CharField(max_length=20)   # register, grant, revoke, request, answer, ticket
    requesting_body = models.CharField(max_length=40)
    holder_body = models.CharField(max_length=40, blank=True)
    official = models.JSONField(default=dict)
    procedure = models.CharField(max_length=80, blank=True)
    purpose = models.CharField(max_length=300, blank=True)
    authorization = models.CharField(max_length=40, blank=True)  # the grant
    ticket = models.CharField(max_length=40, blank=True)
    scopes = models.JSONField(default=list)
    result = models.CharField(max_length=10)   # allowed, denied
    reason = models.CharField(max_length=80, blank=True)
    at = models.CharField(max_length=32)
    previous_hash = models.CharField(max_length=64)
    hash = models.CharField(max_length=64)

    FIELDS = ("n", "case_file_uid", "action", "requesting_body", "holder_body", "official",
              "procedure", "purpose", "authorization", "ticket", "scopes", "result", "reason", "at")

    def body(self):
        return {name: getattr(self, name) for name in self.FIELDS}

    def public(self):
        return {**self.body(), "previous_hash": self.previous_hash, "hash": self.hash}
