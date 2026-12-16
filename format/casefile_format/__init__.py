"""Exchange format for electronic case files, draft 0.1.

The format is the project's own (prototype D20). It follows the structure of
DS 10 of 2023, art. 19, takes the State's technical guide as a reference, and
adds what neither has: identifiers unique across the State (ADR 0005), hashes,
chained registers and a sealed manifest.
"""

FORMAT_VERSION = "0.1-draft"

from .hashing import canonical, chain_hash, sha256_hex, GENESIS  # noqa: E402,F401
from .ids import new_uid, is_uid, body_of  # noqa: E402,F401
