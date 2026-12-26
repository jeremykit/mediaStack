from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
from pathlib import Path
import logging
import sys

# Configure logging to stdout
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s | %(levelname)s | %(name)s | %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S',
    stream=sys.stdout,
)

from app.config import settings
from app.database import init_db, async_session, ensure_default_category
from app.api import auth, sources, tasks, schedules, videos, system, categories, tags, view_codes, upload, video_extensions, images, frames, audio, thumbnail, video_trim, websocket, dashboard
from app.services.scheduler import init_scheduler, shutdown_scheduler
from app.services.recorder import RecorderService
from app.services.reconciler import reconcile_recordings
from app.services.status_monitor import status_monitor
from app.init_admin import create_initial_admin

logger = logging.getLogger(__name__)


def run_migrations():
    """Run Alembic migrations on startup."""
    from alembic.config import Config
    from alembic import command

    alembic_cfg = Config(str(Path(__file__).parent.parent / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(Path(__file__).parent.parent / "alembic"))

    try:
        command.upgrade(alembic_cfg, "head")
        logger.info("Database migrations completed successfully")
    except Exception as e:
        logger.error(f"Failed to run database migrations: {e}")
        raise


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    # Create necessary directories
    settings.storage_path.mkdir(parents=True, exist_ok=True)

    # Create temp directory for uploads
    (settings.storage_path / "temp").mkdir(parents=True, exist_ok=True)

    # Create audio directory for extracted audio files
    (settings.storage_path / "audio").mkdir(parents=True, exist_ok=True)

    # Create thumbnails directory for video thumbnails
    (settings.storage_path / "thumbnails").mkdir(parents=True, exist_ok=True)

    # Create directory for images attached to videos (extension resources)
    (settings.storage_path / "images").mkdir(parents=True, exist_ok=True)

    # Create cache directory for trim-preview frames / storyboard sprites
    (settings.storage_path / "frames").mkdir(parents=True, exist_ok=True)

    # Create directory for per-task FFmpeg recording logs
    settings.record_log_dir.mkdir(parents=True, exist_ok=True)

    # Create database directory BEFORE running migrations
    db_path = Path(settings.database_url.replace("sqlite+aiosqlite:///", ""))
    db_path.parent.mkdir(parents=True, exist_ok=True)

    # Run Alembic migrations before initializing the database
    run_migrations()

    await init_db()
    async with async_session() as db:
        await create_initial_admin(db)
    await ensure_default_category()
    await init_scheduler()
    await status_monitor.start(async_session)

    # Mark tasks that a previous process left pending/recording: their FFmpeg process died
    # with the server, so they would block new recordings for that source forever.
    async with async_session() as db:
        await reconcile_recordings(db)
    yield
    # Shutdown
    # Finalize running recordings first, otherwise FFmpeg is killed mid-write and the
    # recording is left without its index (unplayable).
    await RecorderService.shutdown_all()
    await status_monitor.stop()
    shutdown_scheduler()


app = FastAPI(
    title=settings.app_name,
    lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Access log middleware
# - Always logs errors (status >= 400)
# - Logs all requests when ENABLE_ACCESS_LOG=true
@app.middleware("http")
async def log_requests(request: Request, call_next):
    import time
    start_time = time.time()

    # Get client IP from headers (proxied request)
    client_ip = request.headers.get("X-Forwarded-For", request.client.host if request.client else "unknown")
    if "," in client_ip:
        client_ip = client_ip.split(",")[0].strip()

    try:
        response = await call_next(request)
    except Exception as e:
        # Log unhandled exceptions
        process_time = time.time() - start_time
        print(f"ERROR | {client_ip} | {request.method} {request.url.path} | {type(e).__name__}: {str(e)} | {process_time:.3f}s", flush=True)
        raise

    process_time = time.time() - start_time

    # Always log errors and warnings
    if response.status_code >= 400:
        print(f"ERROR | {client_ip} | {request.method} {request.url.path} | {response.status_code} | {process_time:.3f}s", flush=True)
    # Log all requests if enabled
    elif settings.enable_access_log:
        print(f"ACCESS | {client_ip} | {request.method} {request.url.path} | {response.status_code} | {process_time:.3f}s", flush=True)

    return response


@app.get("/api/health")
async def health_check():
    return {"status": "ok"}

app.include_router(auth.router)
app.include_router(sources.router)
app.include_router(tasks.router)
app.include_router(schedules.router)
app.include_router(videos.router)
app.include_router(system.router)
app.include_router(categories.router)
app.include_router(tags.router)
app.include_router(view_codes.router)
app.include_router(upload.router)
app.include_router(video_extensions.router)
app.include_router(images.router)
app.include_router(frames.router)
app.include_router(audio.router)
app.include_router(thumbnail.router)
app.include_router(video_trim.router)
app.include_router(websocket.router)
app.include_router(dashboard.router)
