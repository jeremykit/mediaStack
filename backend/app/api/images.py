"""Read-only access to images uploaded as video extension resources.

`video_extensions.image_to_response()` hands the frontend `/api/images/<filename>` URLs;
nginx proxies `/api/` to this service, so the backend must serve those files itself.
"""
import mimetypes
import re
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from app.config import settings

router = APIRouter(prefix="/api/images", tags=["images"])

ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp"}
SAFE_FILENAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def image_path_for(filename: str) -> Optional[Path]:
    """Resolve a filename inside the images directory, or None when unsafe/unsupported."""
    if not SAFE_FILENAME.fullmatch(filename) or ".." in filename:
        return None
    if Path(filename).suffix.lower() not in ALLOWED_IMAGE_EXTENSIONS:
        return None

    images_dir = (settings.storage_path / "images").resolve()
    candidate = (images_dir / filename).resolve()
    try:
        candidate.relative_to(images_dir)
    except ValueError:
        return None
    return candidate


def images_dir() -> Path:
    """Directory where uploaded extension images live."""
    return settings.storage_path / "images"


@router.get("/{filename}")
async def get_image(filename: str):
    """Serve an uploaded image. Public, matching `list_video_images`."""
    path = image_path_for(filename)
    if path is None or not path.is_file():
        raise HTTPException(status_code=404, detail="Image not found")

    media_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    return FileResponse(
        path,
        media_type=media_type,
        headers={"Cache-Control": "public, max-age=3600"},
    )
