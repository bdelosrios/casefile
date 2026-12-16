from django.db import models


class Report(models.Model):
    """A document this body produced and sent to another body's case file."""
    uid = models.CharField(max_length=80, unique=True)
    request_id = models.PositiveIntegerField()
    case_file = models.CharField(max_length=80)
    holder = models.CharField(max_length=40)
    title = models.CharField(max_length=300)
    path = models.CharField(max_length=300)
    hash = models.CharField(max_length=64)
    signed_by = models.CharField(max_length=200)
    sent_at = models.DateTimeField(auto_now_add=True)
    index_number = models.PositiveIntegerField(null=True)
