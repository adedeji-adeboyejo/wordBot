"""Check that an HTTP request really came from Discord.

Discord signs every interaction with Ed25519: the X-Signature-Ed25519 header is a
signature over the X-Signature-Timestamp header followed by the raw request body,
made with the app's private key. We check it with the app's public key (Developer
Portal > General Information > Public Key). Anything that fails gets a 401, and
Discord itself sends bad signatures now and then to make sure we refuse them.
"""

from __future__ import annotations

from functools import lru_cache

from nacl.exceptions import BadSignatureError
from nacl.signing import VerifyKey


@lru_cache(maxsize=4)
def _verify_key(public_key_hex: str) -> VerifyKey:
    return VerifyKey(bytes.fromhex(public_key_hex))


def verify_request(
    public_key_hex: str,
    signature_hex: str | None,
    timestamp: str | None,
    body: str | bytes,
) -> bool:
    """True only if the signature matches timestamp + body for this public key."""
    if not signature_hex or not timestamp:
        return False
    body_bytes = body.encode() if isinstance(body, str) else body
    try:
        signature = bytes.fromhex(signature_hex)
        _verify_key(public_key_hex).verify(timestamp.encode() + body_bytes, signature)
    except BadSignatureError, ValueError:  # ValueError: not hex, or the wrong length
        return False
    return True
