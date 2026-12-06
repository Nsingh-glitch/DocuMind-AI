from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.api import (
    analytics,
    auth,
    chat,
    documents,
    extraction,
    integrations,
    insights,
    knowledge_bases,
    organizations,
)
from app.api.deps import DatabaseSession
from app.core.config import settings

app = FastAPI(
    title="DocuMind AI API",
    version="0.1.0",
    description="Tenant-isolated document intelligence platform API.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router, prefix="/api/auth", tags=["authentication"])
app.include_router(
    organizations.router,
    prefix="/api/organizations",
    tags=["organizations"],
)
app.include_router(
    knowledge_bases.router,
    prefix="/api/knowledge-bases",
    tags=["knowledge bases"],
)
app.include_router(
    insights.router,
    prefix="/api/knowledge-bases",
    tags=["knowledge-base insights"],
)
app.include_router(
    integrations.router,
    prefix="/api/integrations",
    tags=["integrations"],
)
app.include_router(
    documents.router,
    prefix="/api/documents",
    tags=["documents"],
)
app.include_router(
    chat.router,
    prefix="/api/chat",
    tags=["chat"],
)
app.include_router(
    analytics.router,
    prefix="/api/analytics",
    tags=["analytics"],
)
app.include_router(
    extraction.router,
    prefix="/api/extractions",
    tags=["structured extraction"],
)


@app.get("/health", tags=["health"])
async def health_check() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/health/db", tags=["health"])
async def database_health_check(db: DatabaseSession) -> dict[str, str]:
    await db.execute(text("SELECT 1"))
    return {"status": "ok", "db": "connected"}
