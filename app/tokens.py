"""Token personal de cada crono (para el futuro portal /c/<token>)."""

import secrets


def nuevo_token() -> str:
    return secrets.token_urlsafe(32)
