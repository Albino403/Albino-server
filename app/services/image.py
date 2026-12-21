import io
import time

from fastapi import UploadFile
from PIL import Image, UnidentifiedImageError

from app.core.errors import AppError

ALLOWED_CONTENT_TYPES = {"image/png", "image/jpeg"}


async def read_image(upload: UploadFile, max_bytes: int) -> tuple[Image.Image, int]:
    """업로드 이미지를 메모리에서만 디코딩한다 (디스크에 저장하지 않음, NFR-06).

    반환: (RGB 이미지, 디코딩 시간 ms)
    """
    if upload.content_type not in ALLOWED_CONTENT_TYPES:
        raise AppError(415, "UNSUPPORTED_MEDIA_TYPE", "image must be PNG or JPEG")

    data = await upload.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise AppError(413, "PAYLOAD_TOO_LARGE", f"image exceeds {max_bytes} bytes")

    start = time.perf_counter()
    try:
        image = Image.open(io.BytesIO(data))
        image.load()
    except (UnidentifiedImageError, OSError) as exc:
        raise AppError(422, "IMAGE_DECODE_FAILED", "could not decode image") from exc
    decode_ms = int((time.perf_counter() - start) * 1000)
    return image.convert("RGB"), decode_ms
