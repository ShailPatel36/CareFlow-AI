from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AuthenticationError
from app.core.time import utcnow
from app.models import AuditDecision, User
from app.schemas.auth import ProfileUpdate
from app.security.passwords import verify_password
from app.services.audit import record_audit


async def authenticate(
    session: AsyncSession, email: str, password: str, request_id: str | None
) -> User:
    user = await session.scalar(select(User).where(func.lower(User.email) == email.lower()))
    # Always run a hash verification so timing doesn't reveal whether the email exists.
    ok = verify_password(password, user.password_hash if user else None)
    if user is None or not ok or not user.is_active:
        await record_audit(
            session,
            actor_user_id=user.id if user else None,
            action="auth.login",
            entity_type="user",
            entity_id=str(user.id) if user else None,
            decision=AuditDecision.DENIED,
            reason="inactive" if (user and ok) else "bad_credentials",
            request_id=request_id,
            commit=True,
        )
        # Same message for every failure: don't leak which part was wrong.
        raise AuthenticationError("Invalid email or password", code="invalid_credentials")

    user.last_login_at = utcnow()
    await record_audit(
        session,
        actor_user_id=user.id,
        action="auth.login",
        entity_type="user",
        entity_id=str(user.id),
        decision=AuditDecision.ALLOWED,
        request_id=request_id,
    )
    await session.commit()
    return user


async def update_profile(session: AsyncSession, user: User, changes: ProfileUpdate) -> User:
    for field, value in changes.model_dump(exclude_unset=True, exclude_none=True).items():
        setattr(user, field, value)
    await session.commit()
    await session.refresh(user)
    return user
