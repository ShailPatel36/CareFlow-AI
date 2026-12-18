import uuid
from datetime import timedelta

import jwt

from app.core.config import get_settings
from app.core.errors import AuthenticationError
from app.core.time import utcnow
from app.models.enums import Role

_ISSUER = "careflow-ai"


def create_access_token(user_id: uuid.UUID, role: Role) -> tuple[str, int]:
    """Returns (token, expires_in_seconds). The role claim is informational only: every request
    re-loads the user from the database, so deactivation or role changes apply immediately."""
    s = get_settings()
    now = utcnow()
    expires = timedelta(minutes=s.jwt_expire_minutes)
    payload = {
        "sub": str(user_id),
        "role": role.value,
        "iss": _ISSUER,
        "iat": now,
        "exp": now + expires,
        "jti": uuid.uuid4().hex,
    }
    return jwt.encode(payload, s.jwt_secret, algorithm=s.jwt_algorithm), int(
        expires.total_seconds()
    )


def decode_access_token(token: str) -> uuid.UUID:
    s = get_settings()
    try:
        payload = jwt.decode(
            token,
            s.jwt_secret,
            algorithms=[s.jwt_algorithm],
            issuer=_ISSUER,
            options={"require": ["sub", "exp", "iat", "iss"]},
        )
        return uuid.UUID(payload["sub"])
    except jwt.ExpiredSignatureError as e:
        raise AuthenticationError("Session expired", code="token_expired") from e
    except (jwt.InvalidTokenError, ValueError) as e:
        raise AuthenticationError("Invalid session", code="invalid_token") from e
