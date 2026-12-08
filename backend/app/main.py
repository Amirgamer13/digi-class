import hmac
import os
import re
from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal

import jwt
import psycopg
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, VerificationError
from fastapi import Depends, FastAPI, Header, HTTPException, status
from pydantic import BaseModel, Field

DATABASE_URL = os.environ.get("DATABASE_URL", "")
JWT_SECRET = os.environ.get("JWT_SECRET", "")
BOOTSTRAP_TOKEN = os.environ.get("BOOTSTRAP_TOKEN", "")
JWT_ALGORITHM = "HS256"
TOKEN_TTL_HOURS = 8
password_hasher = PasswordHasher()

app = FastAPI(
    title="DigiClass Local API",
    description="Local-first school management API for the DigiClass on-premise server.",
    version="0.2.0",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
)


def db_connection():
    if not DATABASE_URL:
        raise HTTPException(status_code=503, detail="پایگاه داده تنظیم نشده است.")
    return psycopg.connect(DATABASE_URL, connect_timeout=5)


def database_check() -> bool:
    try:
        with db_connection() as connection:
            connection.execute("SELECT 1")
        return True
    except Exception:
        return False


def normalize_code(value: str) -> str:
    return value.strip().upper()


def normalize_username(value: str) -> str:
    return value.strip().lower()


def create_access_token(user: dict) -> str:
    if len(JWT_SECRET) < 32:
        raise HTTPException(status_code=503, detail="کلید امنیتی JWT در سرور تنظیم نشده است.")
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user["id"]),
        "school_id": user["school_id"],
        "role": user["role"],
        "iat": now,
        "exp": now + timedelta(hours=TOKEN_TTL_HOURS),
        "iss": "digiclass-local",
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def current_user(authorization: Annotated[str | None, Header()] = None) -> dict:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="ابتدا وارد سامانه شوید.")
    if len(JWT_SECRET) < 32:
        raise HTTPException(status_code=503, detail="کلید امنیتی JWT تنظیم نشده است.")
    token = authorization[7:].strip()
    try:
        claims = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM], issuer="digiclass-local")
        user_id = int(claims["sub"])
        school_id = claims.get("school_id")
    except (jwt.PyJWTError, KeyError, TypeError, ValueError):
        raise HTTPException(status_code=401, detail="نشست معتبر نیست یا منقضی شده است.")
    with db_connection() as connection:
        row = connection.execute(
            """
            SELECT id, school_id, username, full_name, role, is_active
            FROM users WHERE id = %s
            """,
            (user_id,),
        ).fetchone()
    if not row or not row[5] or row[1] != school_id:
        raise HTTPException(status_code=401, detail="حساب کاربری غیرفعال است یا وجود ندارد.")
    return {"id": row[0], "school_id": row[1], "username": row[2],
            "full_name": row[3], "role": row[4]}


def require_school_admin(user: dict = Depends(current_user)) -> dict:
    if user["role"] != "school_admin" or user["school_id"] is None:
        raise HTTPException(status_code=403, detail="این عملیات فقط برای مدیر مدرسه مجاز است.")
    return user


class SetupRequest(BaseModel):
    setup_token: str = Field(min_length=24, max_length=512)
    school_name: str = Field(min_length=2, max_length=200)
    school_code: str = Field(min_length=2, max_length=40, pattern=r"^[A-Za-z0-9_-]+$")
    admin_full_name: str = Field(min_length=2, max_length=200)
    admin_username: str = Field(min_length=3, max_length=100, pattern=r"^[A-Za-z0-9_.-]+$")
    admin_password: str = Field(min_length=12, max_length=256)


class LoginRequest(BaseModel):
    school_code: str = Field(min_length=2, max_length=40)
    username: str = Field(min_length=3, max_length=100)
    password: str = Field(min_length=1, max_length=256)


class UserCreateRequest(BaseModel):
    username: str = Field(min_length=3, max_length=100, pattern=r"^[A-Za-z0-9_.-]+$")
    full_name: str = Field(min_length=2, max_length=200)
    password: str = Field(min_length=12, max_length=256)
    role: Literal["teacher", "student", "parent"]


@app.get("/api/health", tags=["system"])
def health():
    db_ok = database_check()
    result = {
        "service": "digiclass-api",
        "status": "ok" if db_ok else "degraded",
        "database": "connected" if db_ok else "unavailable",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    if not db_ok:
        raise HTTPException(status_code=503, detail=result)
    return result


@app.get("/api/v1/status", tags=["system"])
def system_status():
    if not database_check():
        raise HTTPException(status_code=503, detail="Local database is unavailable")
    return {
        "product": "DigiClass",
        "mode": "local-first",
        "version": app.version,
        "message": "سرور محلی دیجی کلاس آماده پاسخ‌گویی است.",
    }


@app.post("/api/v1/setup", status_code=201, tags=["authentication"])
def initial_setup(payload: SetupRequest):
    if not BOOTSTRAP_TOKEN or len(BOOTSTRAP_TOKEN) < 24:
        raise HTTPException(status_code=503, detail="راه‌اندازی اولیه در تنظیمات سرور فعال نشده است.")
    if not hmac.compare_digest(payload.setup_token, BOOTSTRAP_TOKEN):
        raise HTTPException(status_code=403, detail="کد راه‌اندازی صحیح نیست.")
    school_code = normalize_code(payload.school_code)
    username = normalize_username(payload.admin_username)
    if not re.fullmatch(r"[A-Z0-9_-]{2,40}", school_code):
        raise HTTPException(status_code=422, detail="کد مدرسه نامعتبر است.")
    try:
        with db_connection() as connection:
            # Serialize setup attempts so two requests cannot create competing first admins.
            connection.execute("SELECT pg_advisory_xact_lock(72419381)")
            existing = connection.execute("SELECT EXISTS(SELECT 1 FROM users)").fetchone()[0]
            if existing:
                raise HTTPException(status_code=409, detail="راه‌اندازی اولیه قبلاً انجام شده است.")
            school = connection.execute(
                "INSERT INTO schools (name, school_code) VALUES (%s, %s) RETURNING id",
                (payload.school_name.strip(), school_code),
            ).fetchone()
            user = connection.execute(
                """
                INSERT INTO users (school_id, username, password_hash, full_name, role)
                VALUES (%s, %s, %s, %s, 'school_admin')
                RETURNING id, school_id, username, full_name, role
                """,
                (school[0], username, password_hasher.hash(payload.admin_password),
                 payload.admin_full_name.strip()),
            ).fetchone()
    except psycopg.errors.UniqueViolation:
        raise HTTPException(status_code=409, detail="کد مدرسه یا نام کاربری تکراری است.")
    result_user = {"id": user[0], "school_id": user[1], "username": user[2],
                   "full_name": user[3], "role": user[4]}
    return {"message": "مدرسه و مدیر اولیه با موفقیت ایجاد شدند.",
            "access_token": create_access_token(result_user), "token_type": "bearer",
            "expires_in": TOKEN_TTL_HOURS * 3600, "user": result_user}


@app.post("/api/v1/auth/login", tags=["authentication"])
def login(payload: LoginRequest):
    school_code = normalize_code(payload.school_code)
    username = normalize_username(payload.username)
    with db_connection() as connection:
        row = connection.execute(
            """
            SELECT u.id, u.school_id, u.username, u.password_hash, u.full_name, u.role, u.is_active
            FROM users u JOIN schools s ON s.id = u.school_id
            WHERE s.school_code = %s AND s.is_active = TRUE AND u.username = %s
            """,
            (school_code, username),
        ).fetchone()
    if not row or not row[6]:
        raise HTTPException(status_code=401, detail="کد مدرسه، نام کاربری یا رمز عبور نادرست است.")
    try:
        password_hasher.verify(row[3], payload.password)
    except (VerifyMismatchError, VerificationError):
        raise HTTPException(status_code=401, detail="کد مدرسه، نام کاربری یا رمز عبور نادرست است.")
    if password_hasher.check_needs_rehash(row[3]):
        with db_connection() as connection:
            connection.execute("UPDATE users SET password_hash = %s WHERE id = %s",
                               (password_hasher.hash(payload.password), row[0]))
    user = {"id": row[0], "school_id": row[1], "username": row[2],
            "full_name": row[4], "role": row[5]}
    return {"access_token": create_access_token(user), "token_type": "bearer",
            "expires_in": TOKEN_TTL_HOURS * 3600, "user": user}


@app.get("/api/v1/auth/me", tags=["authentication"])
def who_am_i(user: dict = Depends(current_user)):
    return {"user": user}


@app.get("/api/v1/users", tags=["users"])
def list_users(admin: dict = Depends(require_school_admin)):
    with db_connection() as connection:
        rows = connection.execute(
            """
            SELECT id, username, full_name, role, is_active, created_at
            FROM users WHERE school_id = %s ORDER BY role, full_name
            """,
            (admin["school_id"],),
        ).fetchall()
    return {"items": [
        {"id": r[0], "username": r[1], "full_name": r[2], "role": r[3],
         "is_active": r[4], "created_at": r[5].isoformat()}
        for r in rows
    ]}


@app.post("/api/v1/users", status_code=201, tags=["users"])
def create_user(payload: UserCreateRequest, admin: dict = Depends(require_school_admin)):
    username = normalize_username(payload.username)
    try:
        with db_connection() as connection:
            row = connection.execute(
                """
                INSERT INTO users (school_id, username, password_hash, full_name, role)
                VALUES (%s, %s, %s, %s, %s)
                RETURNING id, username, full_name, role, is_active, created_at
                """,
                (admin["school_id"], username, password_hasher.hash(payload.password),
                 payload.full_name.strip(), payload.role),
            ).fetchone()
    except psycopg.errors.UniqueViolation:
        raise HTTPException(status_code=409, detail="این نام کاربری قبلاً در مدرسه ثبت شده است.")
    return {"id": row[0], "username": row[1], "full_name": row[2], "role": row[3],
            "is_active": row[4], "created_at": row[5].isoformat()}



class UserActiveRequest(BaseModel):
    is_active: bool


@app.patch("/api/v1/users/{user_id}/active", tags=["users"])
def set_user_active(
    user_id: int,
    payload: UserActiveRequest,
    admin: dict = Depends(require_school_admin),
):
    if user_id == admin["id"] and not payload.is_active:
        raise HTTPException(status_code=400, detail="مدیر واردشده نمی‌تواند حساب خودش را غیرفعال کند.")
    with db_connection() as connection:
        row = connection.execute(
            """
            UPDATE users
            SET is_active = %s
            WHERE id = %s AND school_id = %s AND role IN ('teacher', 'student', 'parent')
            RETURNING id, username, full_name, role, is_active
            """,
            (payload.is_active, user_id, admin["school_id"]),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="کاربر در این مدرسه پیدا نشد.")
    return {
        "id": row[0],
        "username": row[1],
        "full_name": row[2],
        "role": row[3],
        "is_active": row[4],
    }
