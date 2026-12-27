import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.agent.llm import LLMService
from app.agent.orchestrator import ConversationOrchestrator
from app.api import chat_routes, eval_routes, ops_routes, webhook_routes
from app.db.database import get_session_factory, init_db
from app.safety.pii import PIIRedactingLogFilter
from app.services.brand_service import ensure_default_brands
from app.tms.client import TMSClient
from app.tms.writeback import IdempotentWriteBackManager


def _configure_logging() -> None:
    root = logging.getLogger()
    if not root.handlers:
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    pii_filter = PIIRedactingLogFilter()
    root.addFilter(pii_filter)
    for h in root.handlers:
        h.addFilter(pii_filter)


@asynccontextmanager
async def lifespan(app: FastAPI):
    _configure_logging()
    await init_db()
    factory = get_session_factory()
    async with factory() as db:
        await ensure_default_brands(db)

    tms_client = TMSClient()
    wb_manager = IdempotentWriteBackManager(tms_client=tms_client)
    orchestrator = ConversationOrchestrator(tms_client=tms_client, writeback=wb_manager, llm=LLMService())

    app.state.tms_client = tms_client
    app.state.writeback_manager = wb_manager
    app.state.orchestrator = orchestrator

    try:
        yield
    finally:
        await tms_client.close()


app = FastAPI(title="Dellivery NDR Rescue", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(eval_routes.router)
app.include_router(chat_routes.router)
app.include_router(ops_routes.router)
app.include_router(webhook_routes.router)


@app.get("/health")
async def health():
    return {"status": "ok"}


# Serve built React SPA if present
_FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if _FRONTEND_DIST.exists():
    assets_dir = _FRONTEND_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    async def serve_spa(full_path: str):
        candidate = _FRONTEND_DIST / full_path
        if full_path and candidate.exists() and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(_FRONTEND_DIST / "index.html")
