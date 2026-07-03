from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles


@asynccontextmanager
async def _lifespan(app: FastAPI):
    from db.session import init_db
    init_db()
    yield


def create_app() -> FastAPI:
    app = FastAPI(title="Agent", version="0.1.0", lifespan=_lifespan)
    from api import health, datasets, ask, runs, cost, quality, derive, library
    app.include_router(health.router)
    app.include_router(datasets.router)
    app.include_router(ask.router)
    app.include_router(runs.router)
    app.include_router(cost.router)
    app.include_router(quality.router)
    app.include_router(derive.router)
    app.include_router(library.router)

    # Phase 3 — privacy-and-uncertainty slice: PII report/override + clarify resume.
    from api import pii as pii_api, clarify as clarify_api
    app.include_router(pii_api.router)
    app.include_router(clarify_api.router)

    # Phase 3 — sessions-memory slice: multi-turn sessions + turn history.
    from api import sessions as sessions_api
    app.include_router(sessions_api.router)

    # `ask_stream` (GET /ask/stream SSE) is built by a concurrent Phase-2 slice.
    # Register it when present; during isolated builds it may not yet exist.
    try:
        from api import ask_stream

        app.include_router(ask_stream.router)
    except ImportError:
        pass

    # Serve the built Next.js static export at /app
    # Run `cd frontend && pnpm build` to generate frontend/out/ before starting.
    # Server starts fine without it (API-only mode when out/ doesn't exist).
    # __file__ = src/api/__init__.py → 3 parents up = repo root
    frontend_out = Path(__file__).resolve().parent.parent.parent / "frontend" / "out"
    if frontend_out.exists():
        app.mount("/app", StaticFiles(directory=str(frontend_out), html=True), name="frontend")

    return app


app = create_app()
