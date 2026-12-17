import os
from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import JSONResponse

from app.core.config import settings
from app.core.database import engine, Base
from app.core.exceptions import OvaLensAPIException, ovalens_exception_handler
from app.api.v1.router import api_router

# Ensure all ORM models are registered with Base
import app.models  # noqa: F401

# Auto-create tables and apply idempotent migrations on startup
Base.metadata.create_all(bind=engine)
from app.core.migrations import run_migrations
run_migrations(engine)

# Ensure local storage directory exists
os.makedirs(settings.STORAGE_DIR, exist_ok=True)

_is_production = str(settings.ENVIRONMENT).strip().lower() == "production"

app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    description="Industrial-Grade Central Backend API for the OvaLens Automated Duck Egg Candling & Hatchery Ecosystem.",
    docs_url=None if _is_production else "/docs",
    redoc_url=None if _is_production else "/redoc",
    openapi_url=None if _is_production else "/openapi.json",
)

# Security Response Headers Middleware
@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    if request.url.path.startswith(settings.API_V1_STR):
        response.headers.setdefault("Cache-Control", "no-store")
    return response


# CORS Middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Exception Handlers
app.add_exception_handler(OvaLensAPIException, ovalens_exception_handler)

# Mount Candling Photo Storage
app.mount("/storage", StaticFiles(directory=settings.STORAGE_DIR), name="storage")

# Mount API Routers
app.include_router(api_router, prefix=settings.API_V1_STR)


@app.get("/", tags=["Health"])
def root():
    return {
        "system": settings.PROJECT_NAME,
        "version": settings.VERSION,
        "environment": settings.ENVIRONMENT,
        "status": "online",
        "docs_url": "/docs"
    }


@app.get(f"{settings.API_V1_STR}/health", tags=["Health"])
def health_check():
    return {
        "status": "healthy",
        "database": "connected",
        "version": settings.VERSION
    }
