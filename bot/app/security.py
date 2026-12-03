"""Admin authentication for write endpoints.

The operator sends `Authorization: Bearer <admin password>`; we compare it against
ADMIN_PASSWORD_HASH (scrypt, stdlib only). Read-only endpoints stay public so the dashboard
loads without a login; every state-changing endpoint depends on `require_admin`.

Generate a hash:  uv run python -m app.security hash
"""

import hashlib
import hmac
import secrets

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.rate_limit import auth_failure_limiter, get_client_ip
from app.settings import Settings, get_settings

_SCRYPT = {"n": 2**14, "r": 8, "p": 1, "dklen": 32}
_bearer = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, **_SCRYPT)
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, salt_hex, digest_hex = stored.split("$")
    except ValueError:
        return False
    if scheme != "scrypt":
        return False
    try:
        salt = bytes.fromhex(salt_hex)
    except ValueError:
        return False
    digest = hashlib.scrypt(password.encode(), salt=salt, **_SCRYPT)
    return hmac.compare_digest(digest.hex(), digest_hex)


def require_admin(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
    settings: Settings = Depends(get_settings),
) -> str:
    """Returns the actor id written to audit_log."""
    client_ip = get_client_ip(request)
    if auth_failure_limiter.is_limited(client_ip):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "too many failed admin auth attempts; try again later",
            headers={"Retry-After": "60"},
        )
    if not settings.admin_password_hash:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "admin auth not configured")
    if creds is None or not verify_password(creds.credentials, settings.admin_password_hash):
        auth_failure_limiter.record(client_ip)
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "invalid admin credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return "web:admin"


if __name__ == "__main__":
    import getpass
    import sys

    if sys.argv[1:] != ["hash"]:
        sys.exit("usage: python -m app.security hash")
    pw = getpass.getpass("admin password: ")
    if pw != getpass.getpass("repeat: "):
        sys.exit("passwords differ")
    print(hash_password(pw))

