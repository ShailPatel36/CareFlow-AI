from datetime import UTC, datetime, timedelta

import jwt
import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models import AuditDecision, AuditLog
from tests.conftest import DEMO_PASSWORD, email, login, sid

pytestmark = pytest.mark.integration


async def test_login_sets_httponly_cookie_and_returns_user(client: AsyncClient) -> None:
    r = await client.post(
        "/api/v1/auth/login", json={"email": email("coord.meera"), "password": DEMO_PASSWORD}
    )
    assert r.status_code == 200
    body = r.json()
    assert body["user"]["role"] == "coordinator"
    assert body["user"]["preferred_language"] == "gu"
    assert "password_hash" not in body["user"]
    cookie = r.headers["set-cookie"]
    assert get_settings().cookie_name in cookie
    assert "HttpOnly" in cookie and "samesite=lax" in cookie.lower()


async def test_login_email_is_case_insensitive(client: AsyncClient) -> None:
    r = await client.post(
        "/api/v1/auth/login", json={"email": email("admin").upper(), "password": DEMO_PASSWORD}
    )
    assert r.status_code == 200


@pytest.mark.parametrize(
    ("who", "password"),
    [("admin", "wrong-password"), ("nobody", DEMO_PASSWORD), ("family.former", DEMO_PASSWORD)],
    ids=["bad-password", "unknown-email", "inactive-user"],
)
async def test_login_failures_are_uniform_and_audited(
    client: AsyncClient, session: AsyncSession, who: str, password: str
) -> None:
    r = await client.post("/api/v1/auth/login", json={"email": email(who), "password": password})
    assert r.status_code == 401
    assert r.json()["error"] == {
        "code": "invalid_credentials",
        "message": "Invalid email or password",
        "request_id": r.headers["x-request-id"],
    }
    denied = await session.scalar(
        select(AuditLog)
        .where(AuditLog.action == "auth.login", AuditLog.decision == AuditDecision.DENIED)
        .order_by(AuditLog.id.desc())
    )
    assert denied is not None


async def test_login_validation_error_envelope(client: AsyncClient) -> None:
    r = await client.post("/api/v1/auth/login", json={"email": "not-an-email", "password": "x"})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "validation_error"


async def test_me_with_cookie_and_with_bearer(client: AsyncClient) -> None:
    headers = await login(client, "family.nisha")
    r_cookie = await client.get("/api/v1/auth/me")
    assert r_cookie.status_code == 200 and r_cookie.json()["full_name"] == "Nisha Mehta"
    client.cookies.clear()
    r_bearer = await client.get("/api/v1/auth/me", headers=headers)
    assert r_bearer.status_code == 200


async def test_me_requires_authentication(client: AsyncClient) -> None:
    r = await client.get("/api/v1/auth/me")
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "not_authenticated"


async def test_expired_and_forged_tokens_rejected(client: AsyncClient) -> None:
    s = get_settings()
    past = datetime.now(UTC) - timedelta(hours=3)
    claims = {"sub": str(sid("user", "admin")), "iss": "careflow-ai", "iat": past}
    expired = jwt.encode({**claims, "exp": past + timedelta(minutes=5)}, s.jwt_secret, "HS256")
    r = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {expired}"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "token_expired"

    now = datetime.now(UTC)
    forged = jwt.encode(
        {**claims, "iat": now, "exp": now + timedelta(hours=1)},
        "attacker-secret-attacker-secret-attacker",
        "HS256",
    )
    r = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {forged}"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "invalid_token"


async def test_token_for_deactivated_user_rejected(
    client: AsyncClient, session: AsyncSession
) -> None:
    headers = await login(client, "family.sarah")
    from app.models import User

    user = await session.get(User, sid("user", "family.sarah"))
    assert user is not None
    user.is_active = False
    await session.flush()
    r = await client.get("/api/v1/auth/me", headers=headers)
    assert r.status_code == 401 and r.json()["error"]["code"] == "inactive_user"


async def test_logout_clears_cookie(client: AsyncClient) -> None:
    await login(client, "admin")
    r = await client.post("/api/v1/auth/logout")
    assert r.status_code == 204
    assert (
        'careflow_session=""' in r.headers["set-cookie"] or "Max-Age=0" in r.headers["set-cookie"]
    )
    assert (await client.get("/api/v1/auth/me")).status_code == 401


async def test_update_profile(client: AsyncClient) -> None:
    headers = await login(client, "family.nisha")
    r = await client.patch(
        "/api/v1/auth/me",
        json={"preferred_language": "gu", "full_name": "Nisha M."},
        headers=headers,
    )
    assert r.status_code == 200
    assert r.json()["preferred_language"] == "gu" and r.json()["full_name"] == "Nisha M."


async def test_update_profile_cannot_change_role(client: AsyncClient) -> None:
    headers = await login(client, "family.nisha")
    r = await client.patch("/api/v1/auth/me", json={"role": "admin"}, headers=headers)
    assert r.status_code == 422
    me = await client.get("/api/v1/auth/me", headers=headers)
    assert me.json()["role"] == "family"


async def test_health_endpoints(client: AsyncClient) -> None:
    assert (await client.get("/health")).json() == {"status": "ok"}
    r = await client.get("/health/ready")
    assert r.status_code == 200 and r.json()["database"] == "up"
