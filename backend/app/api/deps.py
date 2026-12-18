"""FastAPI dependencies: DB session, authenticated user, role guards."""

from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import AuthenticationError, ForbiddenError
from app.database.session import get_session
from app.models import AuditDecision, Role, User
from app.security.tokens import decode_access_token
from app.services.audit import record_audit

SessionDep = Annotated[AsyncSession, Depends(get_session)]

_bearer = HTTPBearer(auto_error=False)


async def get_current_user(
    request: Request,
    session: SessionDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> User:
    """Accepts the HttpOnly session cookie (browser) or a Bearer token (API clients/tests)."""
    token = request.cookies.get(get_settings().cookie_name)
    if credentials is not None:
        token = credentials.credentials
    if not token:
        raise AuthenticationError("Not authenticated")
    user_id = decode_access_token(token)
    user = await session.get(User, user_id)
    if user is None or not user.is_active:
        raise AuthenticationError("Account not found or inactive", code="inactive_user")
    request.state.user_id = str(user.id)
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_roles(*roles: Role) -> Callable[..., Awaitable[User]]:
    allowed = frozenset(roles)

    async def _guard(request: Request, user: CurrentUser, session: SessionDep) -> User:
        if user.role not in allowed:
            await record_audit(
                session,
                actor_user_id=user.id,
                action=f"{request.method} {request.url.path}",
                entity_type="endpoint",
                decision=AuditDecision.DENIED,
                reason=f"role {user.role.value} not in {sorted(r.value for r in allowed)}",
                request_id=getattr(request.state, "request_id", None),
                commit=True,
            )
            raise ForbiddenError("Your role does not permit this action")
        return user

    return _guard
