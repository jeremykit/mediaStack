from pydantic_settings import BaseSettings
from pathlib import Path


class Settings(BaseSettings):
    app_name: str = "MediaStack"
    debug: bool = False

    # Logging
    enable_access_log: bool = False  # Set to true to enable all request logging

    # Database
    database_url: str = "sqlite+aiosqlite:///./data/db/mediastack.db"

    # JWT
    secret_key: str = "change-me-in-production"
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 60 * 24  # 24 hours

    # Storage
    storage_path: Path = Path("./data/videos")

    # Recording
    # Fragmented MP4 keeps an interrupted recording playable (no moov finalize step needed).
    # Set RECORD_FRAGMENTED_MP4=false to fall back to the old "moov written on exit" + faststart mode.
    record_fragmented_mp4: bool = True
    # Target fragment duration in microseconds (2s) -> bounds the loss when FFmpeg is killed.
    record_fragment_duration_us: int = 2_000_000
    # Input read timeout in microseconds (15s) so a dead upstream ends instead of hanging forever.
    # 0 disables the timeout.
    record_io_timeout_us: int = 15_000_000
    # Seconds to wait for FFmpeg to finalize on stop/shutdown before sending SIGKILL.
    # Fragmented MP4 needs no moov rewrite, so 30s is enough.
    record_stop_timeout: int = 30
    # Directory for the full FFmpeg stderr log of every recording task.
    record_log_dir: Path = Path("./data/logs")
    # Stop a recording whose output stopped advancing (upstream ended without closing the socket).
    # 0 disables the watchdog.
    record_idle_timeout: int = 45
    record_idle_check_interval: int = 5
    # Remux the recording into a standard (moov-at-front) MP4 once FFmpeg exits so that the
    # file is editable in video editors and has no trailing partial fragment.
    record_remux_enabled: bool = True
    record_remux_timeout: int = 600
    # Full-decode verification of the final MP4 (ffmpeg -v error -i ... -f null -).
    record_decode_check: bool = True
    # Refuse to start a recording when the storage volume has less free space than this.
    # 0 disables the check.
    record_min_free_mb: int = 2048
    # Path to the untrunc binary (https://github.com/anthwlock/untrunc) used to rebuild a
    # missing MP4 index. Empty falls back to `untrunc` on PATH; both missing disables repair.
    untrunc_bin: str = ""
    # Extra untrunc flags (e.g. "-sv" to stretch video to the audio duration).
    untrunc_args: str = ""

    # Admin
    admin_username: str = "admin"
    admin_password: str = "admin123"

    # CORS
    cors_origins: list[str] = ["http://localhost:5173", "http://localhost:3000"]

    model_config = {"env_file": ".env"}


settings = Settings()
