import os

os.environ.setdefault("DATABASE_URL", "postgresql://unused:unused@localhost/unused")
os.environ.setdefault("JWT_SECRET", "test-secret-that-is-at-least-thirty-two-bytes-long")
os.environ.setdefault("BOOTSTRAP_TOKEN", "test-bootstrap-token-that-is-long-enough")

import jwt

from app import main


def test_username_and_school_code_normalization():
    assert main.normalize_username("  Teacher.One ") == "teacher.one"
    assert main.normalize_code("  sch-01 ") == "SCH-01"


def test_access_token_contains_user_scope_and_expiry(monkeypatch):
    secret = "another-test-secret-that-is-at-least-thirty-two-bytes"
    monkeypatch.setattr(main, "JWT_SECRET", secret)
    token = main.create_access_token(
        {"id": 17, "school_id": 4, "role": "teacher"}
    )

    claims = jwt.decode(
        token,
        secret,
        algorithms=["HS256"],
        issuer="digiclass-local",
    )

    assert claims["sub"] == "17"
    assert claims["school_id"] == 4
    assert claims["role"] == "teacher"
    assert claims["exp"] > claims["iat"]


def test_password_hash_is_not_plain_text_and_verifies():
    raw_password = "A-long-test-password-123!"
    encoded = main.password_hasher.hash(raw_password)

    assert encoded != raw_password
    assert main.password_hasher.verify(encoded, raw_password)
