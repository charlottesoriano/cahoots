import asyncio
from contextlib import asynccontextmanager
import logging
from fastapi import FastAPI, Depends, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from routers import auth, events, expenses, invites, itinerary, polls, webhooks, websockets
from core.config import settings
from core.docs import DESCRIPTION, TAGS
from core.errors import register_error_handlers
from core.limits import BodyLimit
from schemas.errors import ErrorResponse
from database.database import get_session
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession
from services.notification_worker import run_worker

logger = logging.getLogger(__name__)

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
    description=DESCRIPTION,
    openapi_tags=TAGS,
    version="0.1.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
    # shows the real error format in /docs, instead of FastAPI's default one
    responses={"4XX": {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
)
register_error_handlers(app)

app.add_middleware(BodyLimit)

# CORS middleware. added last, so it also covers the errors from the one above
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

@app.get("/", tags=["health"], summary="Is the API running?")
def root():
    """Doesn't touch the database."""
    return {"status": "ok"}

# it only says yes or no: the reason goes to the server log, because anyone can open this
@app.get("/health", tags=["health"], summary="Can the API reach the database?", responses={503: {"model": ErrorResponse}})
async def health(session: AsyncSession = Depends(get_session)):
    """Hosts can call this to check that a deploy worked."""
    try:
        async with asyncio.timeout(5):
            await session.exec(select(1))
    except Exception:
        logger.exception("Health check failed")
        raise HTTPException(status_code=503, detail="The database can't be reached")
    return {"status": "ok"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=settings.DEBUG)
