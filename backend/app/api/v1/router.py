from fastapi import APIRouter
from app.api.v1.endpoints import operators
from app.api.v1.endpoints import auth, devices, batches, breeds, sessions, scans, analytics, reports, users, audit_logs, settings, notifications, models

api_router = APIRouter()
api_router.include_router(operators.router)
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(audit_logs.router)
api_router.include_router(devices.router)
api_router.include_router(models.router)
api_router.include_router(batches.router)
api_router.include_router(breeds.router)
api_router.include_router(sessions.router)
api_router.include_router(scans.router)
api_router.include_router(analytics.router)
api_router.include_router(reports.router)
api_router.include_router(notifications.router)
api_router.include_router(settings.router, prefix="/settings", tags=["Settings"])

