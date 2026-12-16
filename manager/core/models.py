from django.contrib.auth.models import AbstractUser
from django.db import models


class Body(models.Model):
    """A public body served by this manager. Source: DS 10, art. 8."""
    code = models.CharField(max_length=40, unique=True)
    name = models.CharField(max_length=200)
    commune_code = models.CharField(max_length=10, blank=True)
    next_iuie = models.PositiveIntegerField(default=1)

    def public(self):
        return {"codigo": self.code, "nombre": self.name}

    def __str__(self):
        return self.name


class Unit(models.Model):
    body = models.ForeignKey(Body, on_delete=models.CASCADE, related_name="units")
    name = models.CharField(max_length=200)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        unique_together = [("body", "name")]


class User(AbstractUser):
    """A person who works for a body. Two roles (prototype D32): the
    administrator manages users, units and the connector, and does not read
    case files by being one; the official works on case files of their units."""
    ADMIN, OFFICIAL = "admin", "official"
    person_id = models.CharField(max_length=40)
    full_name = models.CharField(max_length=200)
    body = models.ForeignKey(Body, null=True, on_delete=models.PROTECT, related_name="users")
    role = models.CharField(max_length=10, default=OFFICIAL)
    units = models.ManyToManyField(Unit, blank=True, related_name="officials")

    @property
    def is_body_admin(self):
        return self.role == self.ADMIN

    def actor(self):
        return {"tipo": "funcionario", "identificador": self.person_id,
                "nombre": self.full_name, "organismo": self.body.code}


class ServiceAccount(models.Model):
    """The identity of a machine reader (permits P3). Its reads are recorded as
    a machine's, with the purpose it declares."""
    body = models.ForeignKey(Body, on_delete=models.CASCADE, related_name="service_accounts")
    name = models.CharField(max_length=120)
    key_hash = models.CharField(max_length=64, unique=True)
    units = models.ManyToManyField(Unit, blank=True)
    can_write = models.BooleanField(default=False)
    active = models.BooleanField(default=True)

    is_body_admin = False

    def actor(self):
        return {"tipo": "maquina", "identificador": f"cuenta-{self.pk}", "nombre": self.name,
                "organismo": self.body.code}


class AdminLog(models.Model):
    """What an administrator did. Append-only."""
    body = models.ForeignKey(Body, on_delete=models.CASCADE)
    actor = models.JSONField()
    action = models.CharField(max_length=40)
    detail = models.JSONField(default=dict)
    at = models.DateTimeField(auto_now_add=True)
