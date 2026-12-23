"""Opaque random tokens for sessions and invitations. Only their hashes are stored."""

import hashlib
import secrets


def new_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    # The token has 256 bits of entropy, so a plain fast hash is enough.
    return hashlib.sha256(token.encode()).hexdigest()
