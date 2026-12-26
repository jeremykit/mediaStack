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
- `video_extensions.py` - Per-video images/texts/links (upload, list, delete)
- `images.py` - Serves uploaded extension images at `/api/images/<filename>` (public, read-only)
- `frames.py` - Trim preview: `GET /frame?t=`, `/storyboard`, `/storyboard/sprite` (admin only)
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

**Content Management Views:**
- `src/components/VideoManagementPanel.vue` - shared panel for both 录制管理 (`source-type="recorded"`) and 视频管理 (`source-type="uploaded"`); every list request passes `source_type` to `GET /api/videos`, and the panel exposes `refresh()` for parent views
- `src/components/UploadDialog.vue` - chunked upload dialog mounted at the top-right of 视频管理; emits `uploaded` to refresh the list
- `/admin/upload` is no longer a menu item; the route redirects to `/admin/videos`
- Both `recorded` and `uploaded` video files can be trimmed (`video_trimmer.py` only checks `file_type == video`)
- Timestamps come from the backend as naive UTC strings; in the shared list panel format them with `formatBeijingTime()` from `src/utils/datetime.ts` (parses timezone-less values as UTC and renders `Asia/Shanghai`), otherwise browsers show Beijing time - 8h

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
- Command is built by `RecorderService._build_command()`: `ffmpeg -nostdin -rw_timeout <RECORD_IO_TIMEOUT_US> -i <url> -bsf:a aac_adtstoasc -c copy -f mp4 -movflags +frag_keyframe+empty_moov+default_base_moof+delay_moov -frag_duration <RECORD_FRAGMENT_DURATION_US> -min_frag_duration <half of it> -progress pipe:1 <output>`
- `-bsf:a aac_adtstoasc` is mandatory for HLS/TS (ADTS AAC) sources: without it the MP4 muxer rejects the first audio packet with `Malformed AAC bitstream detected` / `Operation not permitted` / `Conversion failed`. It is a no-op for streams already carrying an ASC.
- **`+delay_moov` is mandatory together with `+empty_moov`.** Without it FFmpeg writes moov before `aac_adtstoasc` produces the AAC AudioSpecificConfig, so the `mp4a`/`esds` box lacks tag `0x05`. FFmpeg/ffprobe/decode checks still pass (`profile=-1`), but nginx-vod-module requires AAC tracks to carry `extra_data` ("no extra data was parsed for track" → `VOD_BAD_DATA` → HTTP 404 for every `/vod/<file>/...` URL). `delay_moov` delays moov until the first fragment, after extradata exists; moov stays at the front and interrupted recordings remain playable. Regression test: `tests/test_recording_aac_asc.py`.
- Already-recorded files written without `delay_moov` (logged 2026-12-26) lack the ASC and 404 on `/vod/`; they can be repaired losslessly for video by re-encoding audio only (`ffmpeg -i broken.mp4 -c:v copy -c:a aac -b:a 192k -movflags +faststart fixed.mp4`) or simply re-recorded.
- Recordings are **fragmented MP4**: the index (`moov`) is written up front and every fragment carries its own index, so a recording whose FFmpeg process is killed mid-write stays playable (worst case the last fragment). A plain MP4 only becomes playable after FFmpeg exits and writes `moov`; that is why `+faststart` is no longer used for recording (it also adds a full-file rewrite on exit).
- Set `RECORD_FRAGMENTED_MP4=false` to fall back to the legacy `-movflags +faststart` mode (interruption then leaves a file without `moov`, repairable only with untrunc + a reference file).
- Process management in `RecorderService._processes` / `_tasks` (task_id -> Process / asyncio task)
- Upstream stall detection: `-progress pipe:1` is consumed by `_drain_progress()`; `_watch_progress()` stops the recording when neither `out_time_us` nor output size advances for `RECORD_IDLE_TIMEOUT` (default 45s). This covers dead-but-open RTMP connections and HLS playlist polling.
- FFmpeg's exit code after SIGTERM varies by platform (0/1/255) and 255 is also used for `Task finished with error code: -1`. `_classify_exit()` checks `MUX_ERROR_MARKERS` first (always `failed`), then `_forced_kill`, then a graceful stop marker (`_stopping` / `_idle_stop`, provisional `interrupted`), then rc=0 (`completed`). Once the final file passes `probe()` + `decode_verified()` and is registered, a provisional `interrupted` status is promoted to `completed`; an unplayable output sets status to `failed`.
- Post-recording remux (`_remux_recording()`, enabled by `RECORD_REMUX_ENABLED`): once FFmpeg exits, the fragmented file is losslessly remuxed with `-c copy -movflags +faststart` to a temp file, verified by `media_probe.probe()` and `media_probe.decode_verified()` (full `ffmpeg -v error -f null -`), and atomically replaced in place. Result is a standard moov-at-front MP4 that video editors and nginx-vod handle reliably. A failed remux leaves the playable fragmented file untouched.
- Graceful shutdown: SIGTERM, wait `RECORD_STOP_TIMEOUT` (default 30s) for FFmpeg to finalize, then SIGKILL. `RecorderService.shutdown_all()` runs from the FastAPI lifespan shutdown so deploys/restarts finalize recordings instead of leaving them without an index.
- Per-task FFmpeg log: `<RECORD_LOG_DIR>/record_<task_id>.log` (full stderr). `record_tasks.error_message` holds both errors and informational notes (e.g. `remuxed to standard faststart MP4`); the admin task list renders it under 「录制结果信息」 with a `【成功】`/`【异常】` prefix.
- Duration extraction via ffprobe and full-decode verification after recording completes
- `docker compose exec -T mediastack-server python scripts/active_recordings.py [--stop]` lists/stops running recordings; the deploy scripts run it before `docker compose down`

**Recording Integrity & Repair:**
- `app/services/media_probe.py`: `has_index()` is the cheap structural check (reads 1 MB from the head / 8 MB from the tail looking for `moov`/`moof`); `probe()` runs ffprobe and reports duration + video/audio tracks. `resolve_storage_path()` normalizes DB file paths (absolute for recordings, relative to `settings.storage_path` for uploads/trimmed videos) — always use it before probing or opening a DB `file_path`.
- A `VideoFile` row is only created when `probe()` succeeds; an unplayable recording keeps its file on disk and gets a `- repair required` note appended to `record_tasks.error_message`.
- `app/services/reconciler.py` runs `reconcile_recordings(db)` at startup: tasks left `pending`/`recording` by a killed process become `interrupted` (otherwise `start_recording` would refuse that source forever), their output is probed, and unplayable videos are set to `offline` so they leave the VOD catalogue.
- `app/services/repair_service.py` + `backend/scripts/repair_moov.py` rebuild a missing `moov` with [untrunc](https://github.com/anthwlock/untrunc) against a reference recording of the same source. The damaged file is never modified: the repaired copy is written as `<name>_fixed.mp4`, verified with ffprobe, and only then are the task/video rows updated.
- Repair routing `detect_method()`: fragmented (`moof`) → `remux`; no index → `untrunc`; valid index but AAC missing the AudioSpecificConfig (`media_probe.audio_asc_missing()`, ffprobe profile `-1`) → `audio` (re-encode only the audio at 192k, video stream-copied); otherwise `none`. A remuxed result that still lacks the ASC is chained through the audio step in place. Method `audio` never needs untrunc/reference.
- The admin task list shows 修复/尝试修复 when `repair_available` is true (failed/interrupted, or a completed recording whose AAC config is missing — `api/tasks.py:_repair_available`); `GET /api/tasks` returns `repair_available` per row. `POST /api/tasks/{id}/repair` refuses `none` with 400 ("无需修复").
- **Task deletion is decoupled from the video library (录制管理)**: `DELETE /api/tasks/{id}` deletes only the `record_tasks` row. If a `VideoFile` originates from the task (`VideoFile.task_id == task.id`, or legacy unlinked row with the same recording filename), its `task_id` is set to `NULL` and the mp4 is kept untouched, so the video stays playable/trimmable in 录制管理. Only a recording file that no `VideoFile` references (e.g. a failed/unplayable artifact) is removed from disk. Conversely `DELETE /api/videos/{id}` only removes the video row/file and leaves the task history row alone.
- Repair entry points: `POST /api/tasks/{id}/repair` (background job - untrunc rescans the whole file) and the 修复/尝试修复 button in the admin task list; `python scripts/repair_moov.py [--task-id N | --broken X [--reference Y]] [--method auto|remux|audio|untrunc]` from the CLI.
- untrunc is **not** installed in the image. Put a Linux build under `./data/tools/` on the host (that directory is mounted at `/app/data`) and set `UNTRUNC_BIN=/app/data/tools/untrunc`; without it the repair endpoint returns an explicit error.
- Publishing verifies first: `publish_video` calls `probe()` and returns 400 ("请先修复后再发布") when the file has no index, and `batch_publish_videos` filters with `has_index()`.

**Video Extension Images:**
- Uploads go to `<STORAGE_PATH>/images/<uuid><ext>` and the DB stores that absolute path; `image_to_response()` returns a public URL `/api/images/<filename>`.
- `app/api/images.py` serves that URL with `FileResponse` (safe-filename whitelist, extension whitelist, resolve-inside-images-dir check, `Cache-Control: public, max-age=3600`). nginx proxies `/api/` to the backend, so no nginx location is needed — but the backend route **must** stay registered or every `image_url` 404s while uploads still succeed.
- The admin edit dialog (`VideoExtensions.vue`) and the public detail page (`VideoDetail.vue`) both use `image_url` directly.

**Online Trim Preview (no full-video load):**
- `app/services/frame_extractor.py`: `extract_frame()` puts `-ss` **before** `-i` (input-side seek, reads the keyframe neighbourhood only) and returns one MJPEG via `image2pipe`; `build_storyboard()` samples N evenly spaced points and tiles them into one cached `sprite.jpg` under `<STORAGE_PATH>/frames/<hash>/`. `/api/videos/{id}/frame` remains available even though the dialog now uses 1s clip playback instead of static frame cards.
- The trim dialog (`VideoTrimDialog.vue`) no longer uses the `/api/videos/{id}/stream` direct link. `VideoManagementPanel.vue` fetches `videosApi.getPlayUrl(id)` and passes the HLS URL to `VideoPlayer.vue` (hls.js), so playback downloads only the current segments via the existing `/vod/` nginx-vod-module route.
- Storyboard sprite is fetched as an axios **blob** (so the JWT header is present) and turned into an object URL; plain `<img src>` would drop the admin token. Clicking a strip thumbnail moves the nearest handle and plays its 1s preview.
- Boundary preview: changing the range plays a 1s clip at the changed boundary — start → `[start, start+1s]`, end → `[end-1s, end]`. `VideoPlayer.previewSegment(startAt, seconds)` seeks, plays, and pauses once `currentTime >= startAt + seconds` (rAF + `timeupdate` check, `seconds + 4s` safety timeout); `pause`/`ended` clear the clip. Triggers only on commit (`@change`, input blur/Enter, stepper click), never mid-drag.
- Trial buttons: 「试播前 10 秒」plays `[start, start+min(10, len)]`, 「试播后 10 秒」plays `[max(end-10,start), end]`; both clamped to the selected range.
- Start/end inputs have ±1s suffix steppers (`nudgeStart`/`nudgeEnd`); `timeRange` is the single source of truth so the slider handles follow, and the stepper nudges clamp to `[0, end-1]` / `[start+1, duration]`.
- Timeline ruler (`rulerTicks`): picks the smallest step from `[1,2,5,10,15,30,60,120,180,300,600,900,1800,3600,7200,14400,21600,43200,86400]` with `duration / step <= 7` (≤8 labels, mobile-safe). Labels are compact (`mm:ss`, `h:mm:ss` over an hour); first/last labels are edge-aligned (no overflow), an exact end tick is appended only when it is ≥0.55 step from the last one. The ruler shares the slider's horizontal inset (6px desktop / 4px mobile) so ticks align with the handle centres; it replaced the old two-end `.timeline-labels` line.
- `VideoPlayer.vue` exposes `seek()`/`play()`/`previewSegment()`; seeks/segments requested before `MANIFEST_PARSED` are held as `pendingSeek`/`pendingPreview`. `destroyPlayer()` pauses, `removeAttribute('src')` and `load()`s the media element, and the dialog renders `<VideoPlayer v-if="visible">`, so a reopened/re-trimmed dialog never shows a stale frame. `maxHeight` prop is optional (trim dialog passes `40vh`; other pages keep 16:9).
- Final trimming still runs on the original file with `-ss` + `-c copy`, so preview and output are both keyframe-aligned (≤1 GOP difference). `/vod/` has no auth — noted as a known limitation.

**Task Status Flow:**
- `pending` → `recording` → `completed`/`failed`/`interrupted`
- A graceful stop is provisional `interrupted` only until the remuxed file passes probe + full decode; then it becomes `completed`. Real muxing errors are `failed` even if a stop was requested.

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

**Repairing an Interrupted Recording:**
1. Symptom: the task is `failed`/`interrupted`, `error_message` says "output file is not playable", or the file has a trailing partial fragment.
2. The 修复 button / `POST /api/tasks/{id}/repair` / `python scripts/repair_moov.py` auto-route via `repair_service.choose_method()`:
   - Fragmented MP4 (contains `moof`) → `repair_service.remux_file()`: `ffmpeg -i broken.mp4 -c copy -movflags +faststart fixed.mp4`, verified with `ffprobe` + full decode. **No reference file and no untrunc required** (fast, seconds).
   - Progressive MP4 missing `moov` → `repair_service.repair_file()` with untrunc + a reference recording of the same source (`repair_service.choose_reference()` picks the newest playable one).
3. The result is `<name>_fixed.mp4` next to the damaged file; the original is left untouched. For a task-driven repair the DB is repointed automatically, for a CLI file-mode repair put the file back in place manually (see `docs/plans/2026-10-10-recording-moov-missing-postmortem.md` section 4).
4. `--method remux|untrunc|auto` on the CLI forces a strategy when needed.

## Testing

Backend tests use pytest with async support:
```bash
cd backend
pytest
```

Test configuration in `backend/pytest.ini`. Test fixtures in `backend/tests/conftest.py`.

- `tests/test_recorder_command.py` - the FFmpeg command (`-bsf:a aac_adtstoasc`, `-progress pipe:1`, fragmented flags, no `+faststart`, rollback switch), the free-space guard, progress parsing and the idle watchdog.
- `tests/test_recording_recovery.py` - `media_probe.has_index()`/`probe()` and `reconcile_recordings()` against real ffmpeg-produced samples; the module skips itself when ffmpeg/ffprobe are unavailable.
- `tests/test_repair_remux.py` - `media_probe.is_fragmented()`, `repair_service.choose_method()` and `remux_file()` without untrunc/reference.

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

