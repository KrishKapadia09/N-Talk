"""
JWT token revocation store.

Stateless JWTs can't be "unsigned" once issued, so logout/password-change
previously did nothing except delete the cookie -- a copied token stayed
valid until natural expiry (up to JWT_ACCESS_TOKEN_EXPIRE_MINUTES later).

This module tracks revoked token IDs (jti) so decode_access_token() can
reject them immediately.

NOTE: This default implementation is in-memory and per-process. That's
fine for a single backend instance. If you run multiple backend replicas
(behind a load balancer, in k8s, etc.) swap this for a shared store
(Redis `SETEX revoked:<jti> <ttl> 1`) so revocation is visible to every
instance. The function signatures below are intentionally the same shape
you'd use for a Redis-backed version, so swapping the internals later is
a small change.
"""
import logging
import threading
import time
from datetime import datetime, timezone
from typing import Optional

logger = logging.getLogger(__name__)

_lock = threading.Lock()
# jti -> expiry (unix timestamp), so we can garbage-collect old entries
_revoked: dict[str, float] = {}


def revoke_token(jti: str, exp: Optional[float] = None) -> None:
    """Mark a token's jti as revoked until its natural expiry."""
    if not jti:
        return
    expiry = float(exp) if exp else time.time() + 60 * 60 * 24  # default 24h safety net
    with _lock:
        _revoked[jti] = expiry
    _gc()


def is_token_revoked(jti: str) -> bool:
    """Check whether a jti has been revoked."""
    if not jti:
        return False
    with _lock:
        expiry = _revoked.get(jti)
    if expiry is None:
        return False
    if expiry < time.time():
        # Expired anyway, no need to keep tracking it
        with _lock:
            _revoked.pop(jti, None)
        return False
    return True


def _gc() -> None:
    """Drop expired entries so the in-memory dict doesn't grow forever."""
    now = time.time()
    with _lock:
        expired = [jti for jti, exp in _revoked.items() if exp < now]
        for jti in expired:
            _revoked.pop(jti, None)