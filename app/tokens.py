"""Token personal de cada crono: la única llave de su portal /c/<token>.

32 bytes aleatorios de `secrets` (256 bits): no se puede adivinar ni recorrer.
"""

import secrets


def nuevo_token() -> str:
    return secrets.token_urlsafe(32)
