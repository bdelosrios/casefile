"""The case file as DS 10 of 2023, art. 19, structures it: documents, index,
metadata and registers. The registers are append-only and chained."""
from django.db import models

from core.models import Body, Unit, User


class Person(models.Model):
    """A natural or legal person a case file or a document concerns."""
    identifier = models.CharField(max_length=40, unique=True)
    name = models.CharField(max_length=200)

    def public(self):
        return {"identificador": self.identifier, "nombre": self.name}


class CaseFile(models.Model):
    uid = models.CharField(max_length=80, unique=True)       # unique across the State (ADR 0005)
    iuie = models.CharField(max_length=120)                  # unique within the body (DS 10)
    body = models.ForeignKey(Body, on_delete=models.PROTECT, related_name="case_files")
    unit = models.ForeignKey(Unit, on_delete=models.PROTECT, related_name="case_files")
    procedure_code = models.CharField(max_length=80)
    procedure_name = models.CharField(max_length=200)
    procedure_version = models.CharField(max_length=20, blank=True)
    subject = models.CharField(max_length=300)
    status = models.CharField(max_length=12, default="en_tramite")
    access_level = models.CharField(max_length=10, default="publico")
    nobody_in_particular = models.BooleanField(default=False)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.CharField(max_length=32)
    created_by = models.JSONField()
    node_synced_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = [("body", "iuie")]


class Document(models.Model):
    uid = models.CharField(max_length=80, unique=True)
    case_file = models.ForeignKey(CaseFile, on_delete=models.PROTECT, related_name="documents")
    type = models.CharField(max_length=80)
    title = models.CharField(max_length=300)
    issuer = models.JSONField()                  # {"codigo", "nombre"}
    issued_at = models.CharField(max_length=32)
    folio = models.CharField(max_length=80, blank=True)
    verification_code = models.CharField(max_length=80, blank=True)
    media_type = models.CharField(max_length=120)
    file = models.FileField(upload_to="unused", max_length=300)
    hash = models.CharField(max_length=64)
    origin = models.CharField(max_length=20)     # creado, presentado, interoperabilidad, maquina
    interoperability = models.JSONField(null=True, blank=True)
    required_signature = models.CharField(max_length=10, default="ninguna")
    # incorporado when no signature is required; else borrador, en_firma, firmado; or retirado
    state = models.CharField(max_length=12)
    proposed = models.BooleanField(default=False)   # sent by a machine, awaiting a person (P5)
    reserved = models.BooleanField(default=False)
    nobody_in_particular = models.BooleanField(default=False)
    signature_kind = models.CharField(max_length=10, blank=True)
    signatures = models.JSONField(default=list, blank=True)
    final_certificate = models.JSONField(null=True, blank=True)

    @property
    def frozen(self):
        return self.state in ("en_firma", "firmado", "retirado")


class Concern(models.Model):
    """Whom a case file or a document is for, or on whose behalf (D35)."""
    case_file = models.ForeignKey(CaseFile, null=True, blank=True, on_delete=models.CASCADE,
                                  related_name="concerns")
    document = models.ForeignKey(Document, null=True, blank=True, on_delete=models.CASCADE,
                                 related_name="concerns")
    person = models.ForeignKey(Person, on_delete=models.PROTECT)
    relation = models.CharField(max_length=24)   # para, en_representacion_de

    def public(self):
        return {**self.person.public(), "relacion": self.relation}


class DocumentState(models.Model):
    """The history of a document: every state with the hash at that moment (D25)."""
    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name="history")
    state = models.CharField(max_length=12)
    hash = models.CharField(max_length=64)
    at = models.CharField(max_length=32)
    actor = models.JSONField()

    class Meta:
        ordering = ["id"]


class IndexEntry(models.Model):
    case_file = models.ForeignKey(CaseFile, on_delete=models.CASCADE, related_name="index")
    number = models.PositiveIntegerField()
    kind = models.CharField(max_length=24, default="documento")
    document = models.OneToOneField(Document, on_delete=models.PROTECT, related_name="index_entry")
    hash = models.CharField(max_length=64)
    incorporated_at = models.CharField(max_length=32)
    incorporated_by = models.JSONField()

    class Meta:
        unique_together = [("case_file", "number")]
        ordering = ["number"]


class Register(models.Model):
    """Common shape of the chained registers."""
    case_file = models.ForeignKey(CaseFile, on_delete=models.CASCADE, related_name="+")
    n = models.PositiveIntegerField()
    entry = models.JSONField()        # the entry as the format writes it, without hashes
    previous_hash = models.CharField(max_length=64)
    hash = models.CharField(max_length=64)

    class Meta:
        abstract = True
        unique_together = [("case_file", "n")]
        ordering = ["n"]

    def line(self):
        return {**self.entry, "n": self.n, "hash_anterior": self.previous_hash, "hash": self.hash}


class TraceEntry(Register):
    """DS 10, art. 11 no. 1."""


class AccessEntry(Register):
    """DS 10, art. 11 no. 2 and art. 37. Written before the content is returned."""


class ActEntry(Register):
    """DS 10, art. 19 no. 6."""


class SigningRequest(models.Model):
    """A document put to signature: frozen, with the place of every mark fixed."""
    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name="signing_requests")
    kind = models.CharField(max_length=10)       # one kind for the whole document
    frozen_hash = models.CharField(max_length=64)
    status = models.CharField(max_length=12, default="open")  # open, completed, withdrawn
    created_by = models.JSONField()
    created_at = models.CharField(max_length=32)


class SignatureSlot(models.Model):
    request = models.ForeignKey(SigningRequest, on_delete=models.CASCADE, related_name="slots")
    order = models.PositiveIntegerField()
    signer = models.ForeignKey(User, on_delete=models.PROTECT)
    field = models.CharField(max_length=40)
    page = models.PositiveIntegerField()
    x = models.FloatField()
    y = models.FloatField()
    width = models.FloatField()
    height = models.FloatField()
    signed_at = models.CharField(max_length=32, blank=True)

    class Meta:
        ordering = ["order"]


class OutgoingRequest(models.Model):
    """A request this body made to another through the node (D22)."""
    case_file = models.ForeignKey(CaseFile, on_delete=models.CASCADE, related_name="requests")
    node_id = models.PositiveIntegerField()
    asked = models.JSONField()
    what = models.CharField(max_length=500)
    purpose = models.CharField(max_length=300)
    status = models.CharField(max_length=12, default="open")
    answer_document = models.CharField(max_length=80, blank=True)
    created_at = models.CharField(max_length=32)
