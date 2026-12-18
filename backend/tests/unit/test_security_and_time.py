import importlib.util
import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import jwt
import pytest

from app.core.config import get_settings
from app.core.errors import AuthenticationError
from app.core.time import agency_today, agency_tomorrow
from app.models import PG_ENUMS, Role
from app.security.passwords import hash_password, verify_password
from app.security.tokens import create_access_token, decode_access_token


def test_password_hash_roundtrip() -> None:
    h = hash_password("s3cret-pass")
    assert h.startswith("$argon2id$")
    assert verify_password("s3cret-pass", h)
    assert not verify_password("wrong", h)
    assert not verify_password("anything", None)
    assert not verify_password("anything", "not-a-hash")


def test_token_roundtrip() -> None:
    uid = uuid.uuid4()
    token, expires_in = create_access_token(uid, Role.FAMILY)
    assert expires_in == get_settings().jwt_expire_minutes * 60
    assert decode_access_token(token) == uid


def test_expired_token_rejected() -> None:
    s = get_settings()
    past = datetime.now(UTC) - timedelta(hours=2)
    token = jwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "iss": "careflow-ai",
            "iat": past,
            "exp": past + timedelta(minutes=1),
        },
        s.jwt_secret,
        algorithm=s.jwt_algorithm,
    )
    with pytest.raises(AuthenticationError) as exc:
        decode_access_token(token)
    assert exc.value.code == "token_expired"


def test_forged_token_rejected() -> None:
    now = datetime.now(UTC)
    token = jwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "iss": "careflow-ai",
            "iat": now,
            "exp": now + timedelta(hours=1),
        },
        "a-different-secret-that-is-long-enough-for-hs256",
        algorithm="HS256",
    )
    with pytest.raises(AuthenticationError) as exc:
        decode_access_token(token)
    assert exc.value.code == "invalid_token"


def test_alg_none_rejected() -> None:
    token = jwt.encode({"sub": str(uuid.uuid4()), "iss": "careflow-ai"}, key=None, algorithm="none")
    with pytest.raises(AuthenticationError):
        decode_access_token(token)


def test_relative_dates_use_agency_timezone() -> None:
    # 2026-12-18 03:00 UTC is still 2026-12-17 in New York (UTC-5).
    instant = datetime(2026, 12, 18, 3, 0, tzinfo=UTC)
    assert agency_today(instant) == date(2026, 12, 17)
    assert agency_tomorrow(instant) == date(2026, 12, 18)


def test_migration_enum_snapshot_matches_models() -> None:
    """Guards against model enums drifting from the hand-maintained list in the migration."""
    path = next((Path(__file__).parents[2] / "migrations" / "versions").glob("*initial_schema.py"))
    spec = importlib.util.spec_from_file_location("initial_schema", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    expected = {name: tuple(m.value for m in cls) for name, cls in PG_ENUMS.items()}
    assert module.ENUMS == expected
