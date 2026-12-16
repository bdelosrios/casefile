"""Identifiers unique across the State (ADR 0005).

``<code of the creating body>.<ULID>``, for example
``MUN-99001.01JF3Z07BY79KA1307SR9X4MV3``. No central issuer is needed: a body
creates identifiers while the node is unreachable and two bodies never collide.
The institutional IUIe of DS 10 is a separate field.
"""
import re

from ulid import ULID

UID_PATTERN = r"^[A-Z0-9][A-Z0-9-]{1,30}\.[0-9A-HJKMNP-TV-Z]{26}$"
_UID = re.compile(UID_PATTERN)


def new_uid(body_code: str) -> str:
    return f"{body_code}.{ULID()}"


def is_uid(value: str) -> bool:
    return isinstance(value, str) and bool(_UID.match(value))


def body_of(uid: str) -> str:
    return uid.rsplit(".", 1)[0]
