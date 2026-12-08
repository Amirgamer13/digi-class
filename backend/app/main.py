import os
from datetime import datetime, timezone

import psycopg
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

DATABASE_URL = os.environ.get("DATABASE_URL", "")

app = FastAPI(
    title="DigiClass Local API",
    description="Local-first school management API for the DigiClass on-premise server.",
    version="0.1.0",
)

# The web UI and API are served from the same origin by the local Nginx gateway.
# CORS is intentionally not opened to arbitrary origins.

def database_check() -> bool:
    if not DATABASE_URL:
        return False
    try:
        with psycopg.connect(DATABASE_URL, connect_timeout=3) as connection:
            connection.execute("SELECT 1")
        return True
    except Exception:
        return False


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


@app.get("/api/docs-link", include_in_schema=False)
def docs_link():
    return {"message": "API documentation is available at /api/docs"}
