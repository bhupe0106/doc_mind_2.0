"""API v1 router assembly."""

from fastapi import APIRouter

from app.api.v1 import admin, analytics, auth, chat, documents, studio, users, workspaces

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(workspaces.router)
api_router.include_router(documents.router)
api_router.include_router(chat.router)
api_router.include_router(studio.summaries_router)
api_router.include_router(studio.comparison_router)
api_router.include_router(studio.studio_router)
api_router.include_router(analytics.router)
api_router.include_router(admin.router)
