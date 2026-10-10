# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

MediaStack is a live streaming recording and video-on-demand (VOD) system. It supports recording live streams from RTMP/RTSP/HLS sources, managing recorded videos, uploading media files, and providing VOD playback with access control via viewing codes.

**Tech Stack:**
- Backend: FastAPI + SQLAlchemy (async) + SQLite
- Frontend: Vue 3 + Element Plus + TypeScript + Vite
- Media Processing: FFmpeg (recording, audio extraction)
- VOD Delivery: nginx-vod-module (MP4 to HLS conversion)

<!-- graphify-rules-start (managed by `graphify init`) -->
## Use Graphify before grep

This repository is indexed by Graphify: a code graph over its call, dependency, and test structure, exposed through a connected Graphify MCP server. Before reaching for grep or reading files, use the Graphify tools your MCP client lists (their exact names and descriptions are in the server's tool list) for what the graph knows and a text search does not:

- find where a symbol, function, or class is defined (instead of grepping for it)
- understand how something works, or where a behavior is handled
- find who calls a function, or what it calls
- see what a change affects (its blast radius) and which tests cover it
- map a file's dependencies and dependents

Fall back to grep or file reads only for what the graph does not model: literal string or comment matches, non-indexed files, or reading a file you have already located. If no Graphify tools are listed, check the MCP server connection.
<!-- graphify-rules-end -->

## Development Commands

### Backend

```bash
cd backend
pip install -r requirements.txt
uvicorn app.main:app --reload
```

The backend runs on `http://localhost:8000` by default. API docs available at `/docs`.

**Environment Configuration:**
- Copy `backend/.env.example` to `backend/.env` for local development
- Key settings in `backend/app/config.py`: database URL, JWT secret, storage path, admin credentials

### Frontend

```bash
cd frontend
npm install
npm run dev
```

The frontend dev server runs on `http://localhost:5173` by default.

**Build for production:**
```bash
cd frontend
npm run build
```

### Docker Deployment

```bash
docker-compose up -d
```

Access the application at `http://localhost`.

## Architecture

### Backend Structure

**Core Components:**
- `app/main.py` - FastAPI application entry point with lifespan management (DB init, scheduler init, admin creation)
- `app/config.py` - Pydantic settings with environment variable support
- `app/database.py` - Async SQLAlchemy engine and session management

**API Layer (`app/api/`):**
- `auth.py` - JWT authentication (login, token generation)
- `sources.py` - Live source management (CRUD operations)
- `schedules.py` - Scheduled recording management (cron-based)
- `tasks.py` - Recording task management (start/stop recording)
- `videos.py` - Video file management (list, upload, metadata)
- `system.py` - System monitoring (CPU, memory, disk, bandwidth)
- `deps.py` - Dependency injection (authentication, DB session)

**Data Models (`app/models/`):**
- `admin.py` - Admin user model
- `source.py` - Live source configuration (name, URL, protocol)
- `schedule.py` - Scheduled recording plans (cron expression, source reference)
- `task.py` - Recording task tracking (status, file path, timestamps)
- `video.py` - Video file metadata (title, description, category, tags)

**Services (`app/services/`):**
- `recorder.py` - FFmpeg-based recording service (start/stop recording, process management)
- `scheduler.py` - APScheduler integration (cron job management, schedule persistence)
- `stream_checker.py` - Stream availability checking

**Key Patterns:**
- All database operations use async SQLAlchemy with `AsyncSession`
- Recording tasks run as background asyncio tasks spawning FFmpeg subprocesses
- Scheduler uses APScheduler with SQLAlchemy job store for persistence
- JWT authentication with dependency injection via `get_current_user`

### Frontend Structure

**Entry Point:**
- `src/main.ts` - Vue app initialization with Element Plus, Pinia, and Router

**Key Directories:**
- `src/api/` - Axios-based API client modules
- `src/views/` - Page components (admin dashboard, video player, etc.)
- `src/components/` - Reusable UI components
- `src/stores/` - Pinia state management stores
- `src/router/` - Vue Router configuration

### Data Flow

**Recording Workflow:**
1. Admin creates a live source via `sources.py` API
2. Admin creates a schedule (optional) or manually starts recording via `tasks.py` API
3. `RecorderService.start_recording()` creates a `RecordTask` and spawns FFmpeg subprocess
4. FFmpeg records stream to MP4 file in `storage_path`
5. On completion, `VideoFile` record is created with metadata
6. Admin can edit video metadata and publish for VOD playback

**Scheduled Recording:**
1. `schedules.py` API creates a `Schedule` with cron expression
2. `scheduler.py` registers APScheduler job
3. At scheduled time, `scheduled_recording_job()` checks if source is already recording
4. If not, starts recording via `RecorderService.start_recording()`

**VOD Playback:**
1. Frontend requests video list from `videos.py` API
2. nginx-vod-module serves MP4 files as HLS streams
3. Frontend uses hls.js to play HLS streams in browser

## Important Implementation Details

**FFmpeg Recording:**
- Command is built by `RecorderService._build_command()`: `ffmpeg -nostdin -rw_timeout <RECORD_IO_TIMEOUT_US> -i <url> -c copy -f mp4 -movflags +frag_keyframe+empty_moov+default_base_moof -frag_duration <RECORD_FRAGMENT_DURATION_US> -min_frag_duration <half of it> <output>`
- Recordings are **fragmented MP4**: the index (`moov`) is written up front and every fragment carries its own index, so a recording whose FFmpeg process is killed mid-write stays playable (worst case the last fragment). A plain MP4 only becomes playable after FFmpeg exits and writes `moov`; that is why `+faststart` is no longer used for recording (it also adds a full-file rewrite on exit).
- Set `RECORD_FRAGMENTED_MP4=false` to fall back to the legacy `-movflags +faststart` mode (interruption then leaves a file without `moov`, repairable only with untrunc + a reference file).
- Process management in `RecorderService._processes` / `_tasks` (task_id -> Process / asyncio task)
- Graceful shutdown: SIGTERM, wait `RECORD_STOP_TIMEOUT` (default 120s) for FFmpeg to finalize, then SIGKILL. `RecorderService.shutdown_all()` runs from the FastAPI lifespan shutdown so deploys/restarts finalize recordings instead of leaving them without an index.
- Per-task FFmpeg log: `<RECORD_LOG_DIR>/record_<task_id>.log` (full stderr); the last 500 characters are also stored in `record_tasks.error_message`
- Duration extraction via ffprobe after recording completes
- `docker compose exec -T mediastack-server python scripts/active_recordings.py [--stop]` lists/stops running recordings; the deploy scripts run it before `docker compose down`

**Recording Integrity & Repair:**
- `app/services/media_probe.py`: `has_index()` is the cheap structural check (reads 1 MB from the head / 8 MB from the tail looking for `moov`/`moof`); `probe()` runs ffprobe and reports duration + video/audio tracks. Use them whenever a file is about to be trusted.
- A `VideoFile` row is only created when `probe()` succeeds; an unplayable recording keeps its file on disk and gets a `- repair required` note appended to `record_tasks.error_message`.
- `app/services/reconciler.py` runs `reconcile_recordings(db)` at startup: tasks left `pending`/`recording` by a killed process become `interrupted` (otherwise `start_recording` would refuse that source forever), their output is probed, and unplayable videos are set to `offline` so they leave the VOD catalogue.
- `app/services/repair_service.py` + `backend/scripts/repair_moov.py` rebuild a missing `moov` with [untrunc](https://github.com/anthwlock/untrunc) against a reference recording of the same source. The damaged file is never modified: the repaired copy is written as `<name>_fixed.mp4`, verified with ffprobe, and only then are the task/video rows updated.
- Repair entry points: `POST /api/tasks/{id}/repair` (background job - untrunc rescans the whole file) and the 修复/尝试修复 button in the admin task list; `python scripts/repair_moov.py [--task-id N | --broken X --reference Y]` from the CLI.
- untrunc is **not** installed in the image. Put a Linux build under `./data/tools/` on the host (that directory is mounted at `/app/data`) and set `UNTRUNC_BIN=/app/data/tools/untrunc`; without it the repair endpoint returns an explicit error.
- Publishing verifies first: `publish_video` calls `probe()` and returns 400 ("请先修复后再发布") when the file has no index, and `batch_publish_videos` filters with `has_index()`.

**Task Status Flow:**
- `pending` → `recording` → `completed`/`failed`/`interrupted`
- Status 255 from FFmpeg indicates user interruption (SIGTERM)

**Database Initialization:**
- Alembic migrations run on startup via `run_migrations()` in `main.py`
- `init_db()` creates any remaining tables via `Base.metadata.create_all`
- `create_initial_admin()` ensures default admin user exists

**Scheduler Persistence:**
- APScheduler uses SQLAlchemy job store (sync SQLite URL)
- Jobs survive application restarts
- Active schedules are reloaded on startup in `init_scheduler()`

**CORS Configuration:**
- Default origins: `http://localhost:5173`, `http://localhost:3000`
- Configure via `CORS_ORIGINS` environment variable (comma-separated)

## Common Workflows

**Adding a New API Endpoint:**
1. Define Pydantic schemas in `app/schemas/`
2. Create router in `app/api/` with endpoint handlers
3. Include router in `app/main.py`
4. Add corresponding API client function in `frontend/src/api/`

**Adding a New Database Model:**
1. Create model class in `app/models/` inheriting from `Base`
2. Import model in `app/models/__init__.py`
3. Generate migration: `cd backend && alembic revision --autogenerate -m "description"`
4. Review and adjust the generated migration file in `alembic/versions/`
5. Migrations run automatically on startup, or manually via `alembic upgrade head`

**Database Migrations (Alembic):**
- Alembic is used for database schema migrations
- Migrations run automatically on application startup via `run_migrations()` in `main.py`
- Migration files are in `backend/alembic/versions/`
- To create a new migration: `cd backend && alembic revision --autogenerate -m "description"`
- To manually run migrations: `cd backend && alembic upgrade head`
- To rollback: `cd backend && alembic downgrade -1`
- SQLite requires `render_as_batch=True` for ALTER TABLE operations (configured in `env.py`)

**Modifying Recording Logic:**
- Core logic in `RecorderService` class (`app/services/recorder.py`)
- FFmpeg command construction in `_build_command()`
- Process lifecycle management in `start_recording()`, `stop_recording()` and `shutdown_all()`

**Repairing a Recording That Has No Index:**
1. Symptom: the task is `failed`/`interrupted`, `error_message` says "output file is not playable", and ffmpeg reports `moov atom not found`.
2. Pick a playable recording of the same source as reference (`repair_service.choose_reference()` does this automatically, newest first).
3. Run the repair: admin task list 修复 button, `POST /api/tasks/{id}/repair`, or `python scripts/repair_moov.py --task-id <id>`.
4. The result is `<name>_fixed.mp4` next to the damaged file; the original is left untouched. For a task-driven repair the DB is repointed automatically, for a CLI file-mode repair put the file back in place manually (see `docs/plans/2026-10-10-recording-moov-missing-postmortem.md` section 4).

## Testing

Backend tests use pytest with async support:
```bash
cd backend
pytest
```

Test configuration in `backend/pytest.ini`. Test fixtures in `backend/tests/conftest.py`.

- `tests/test_recorder_command.py` - the FFmpeg command (fragmented flags, no `+faststart`, rollback switch), the free-space guard and the idle watchdog.
- `tests/test_recording_recovery.py` - `media_probe.has_index()`/`probe()` and `reconcile_recordings()` against real ffmpeg-produced samples; the module skips itself when ffmpeg/ffprobe are unavailable.

## Security Notes

- JWT tokens expire after 24 hours (configurable via `ACCESS_TOKEN_EXPIRE_MINUTES`)
- Admin password hashed with bcrypt
- Default credentials: `admin/admin123` (change in production via environment variables)
- Viewing codes control access to video categories (not yet implemented)

## External Dependencies

**Required System Tools:**
- FFmpeg 5.0+ (for recording and media processing)
- FFprobe (bundled with FFmpeg, for duration extraction)
- nginx with nginx-vod-module (for production VOD delivery)

**Python Dependencies:**
- FastAPI for async web framework
- SQLAlchemy 2.0+ with aiosqlite for async database
- Alembic for database migrations
- APScheduler for cron-based scheduling
- python-jose for JWT handling
- passlib with bcrypt for password hashing
- psutil for system monitoring

**Frontend Dependencies:**
- Vue 3 with Composition API
- Element Plus for UI components
- hls.js for HLS playback
- Pinia for state management
- Vue Router for routing


## Note:

After each task is completed, you need to remind me whether to commit via Git. There are three options:

1. Commit but do not push

2. Commit and push

3. Do not commit this time.


## Note 2:

If the changes and additions made to the local system are not reflected in the requirements document, the requirements document, test code, and test case report need to be updated.

      IMPORTANT: this context may or may not be relevant to your tasks. You should not respond to this context unless it is highly relevant to your task.

