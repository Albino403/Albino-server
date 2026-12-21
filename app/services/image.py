import hashlib
import io
import time

from fastapi import UploadFile
from PIL import Image, UnidentifiedImageError

from app.core.errors import AppError

ALLOWED_CONTENT_TYPES = {"image/png", "image/jpeg"}


async def read_upload(upload: UploadFile, max_bytes: int) -> bytes:
    """업로드 형식·크기를 검사하고 바이트를 메모리로 읽는다 (디스크에 저장하지 않음, NFR-06)."""
    if upload.content_type not in ALLOWED_CONTENT_TYPES:
        raise AppError(415, "UNSUPPORTED_MEDIA_TYPE", "image must be PNG or JPEG")

    data = await upload.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise AppError(413, "PAYLOAD_TOO_LARGE", f"image exceeds {max_bytes} bytes")
    return data


# 파일 앞부분 서명: PNG, JPEG
_MAGIC = (b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff")


def check_image_bytes(data: bytes, max_bytes: int) -> bytes:
    """Content-Type 이 없는 바이너리(WS /stream)용 검사: 크기 413, PNG·JPEG 서명이 아니면 415."""
    if len(data) > max_bytes:
        raise AppError(413, "PAYLOAD_TOO_LARGE", f"image exceeds {max_bytes} bytes")
    if not data.startswith(_MAGIC):
        raise AppError(415, "UNSUPPORTED_MEDIA_TYPE", "image must be PNG or JPEG")
    return data


def frame_hash(data: bytes) -> str:
    """같은 프레임인지 비교하기 위한 해시 (OCR-05)."""
    return hashlib.blake2b(data, digest_size=16).hexdigest()


def decode_image(data: bytes) -> tuple[Image.Image, int]:
    """반환: (RGB 이미지, 디코딩 시간 ms)"""
    start = time.perf_counter()
    try:
        image = Image.open(io.BytesIO(data))
        image.load()
    except (UnidentifiedImageError, OSError) as exc:
        raise AppError(422, "IMAGE_DECODE_FAILED", "could not decode image") from exc
    decode_ms = int((time.perf_counter() - start) * 1000)
    return image.convert("RGB"), decode_ms


async def read_image(upload: UploadFile, max_bytes: int) -> tuple[Image.Image, int]:
    """read_upload + decode_image. 반환: (RGB 이미지, 디코딩 시간 ms)"""
    return decode_image(await read_upload(upload, max_bytes))
