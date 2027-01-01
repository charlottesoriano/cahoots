import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends
from fastapi.middleware.cors import CORSMiddleware
from routers import auth, events, expenses, invites, itinerary, polls, webhooks, websockets
from core.config import settings
from core.errors import register_error_handlers
from schemas.errors import ErrorResponse
from database.database import get_session, engine
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from services.notification_worker import run_worker

# runs once when the app starts (before yield) and once when it stops (after yield)
@asynccontextmanager
async def lifespan(app: FastAPI):
    if not settings.RUN_WORKER_IN_API:
        yield
        return
    stop = asyncio.Event()
    worker = asyncio.create_task(run_worker(stop))
    yield
    # let it finish the batch it is working on, but don't block shutdown forever
    stop.set()
    await asyncio.wait([worker], timeout=20)

# FastAPI app
app = FastAPI(
    title="Cahoots API",
    description="API for the Cahoots project",
    version="0.1.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
    # shows the real error format in /docs, instead of FastAPI's default one
    responses={"4XX": {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
)
register_error_handlers(app)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
app.include_router(auth.router, prefix=settings.API_PREFIX)
app.include_router(events.router, prefix=settings.API_PREFIX)
app.include_router(expenses.router, prefix=settings.API_PREFIX)
app.include_router(invites.router, prefix=settings.API_PREFIX)
app.include_router(itinerary.router, prefix=settings.API_PREFIX)
app.include_router(polls.router, prefix=settings.API_PREFIX)
app.include_router(webhooks.router, prefix=settings.API_PREFIX)
app.include_router(websockets.router, prefix=settings.API_PREFIX)

# Health check endpoint
@app.get("/")
def health_check():
    # to-do: further health checks (will use healthcheck done on metropulse backend)
    return {"status": "ok"}

# TEST SUPABASE CONNECTION
@app.get("/test-db-connection")
async def test_db_connection(session: AsyncSession = Depends(get_session)):
    try:
        result = await session.execute(text("SELECT version();"))
        version = result.scalar()
        return {"status": "connected", "postgres_version": version}
    except Exception as e:
        return {"status": "error", "message": str(e)}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=settings.DEBUG)
