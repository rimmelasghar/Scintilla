"""Keyed pseudonyms (ARCHITECTURE.md §6.4).

``<key_version>:<kind>:<hex>`` where hex is a truncated HMAC-SHA256 over the kind
and value. The version prefix means a rotated key yields visibly different
pseudonyms instead of silently unlinkable ones.
"""

from __future__ import annotations

import hashlib
import hmac

from pydantic import SecretStr

_DIGEST_HEX_CHARS = 32  # 128 bits: collision-safe at any realistic population size


class Pseudonymizer:
    __slots__ = ("_key", "_version")

    def __init__(self, key: SecretStr, version: str) -> None:
        self._key = key.get_secret_value().encode()
        self._version = version

    def __repr__(self) -> str:
        return f"Pseudonymizer(version={self._version!r}, key=**********)"

    def pseudonym(self, kind: str, value: str) -> str:
        mac = hmac.new(self._key, f"{kind}\x00{value}".encode(), hashlib.sha256)
        return f"{self._version}:{kind}:{mac.hexdigest()[:_DIGEST_HEX_CHARS]}"
