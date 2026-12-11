"""Чтение снимка и выпрямление четырёхугольных областей для OCR."""

from io import BytesIO

import cv2
import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

from app.core.exceptions import ApiError


def decode_photo(photo: bytes, max_pixels: int) -> np.ndarray:
    """JPEG/PNG -> BGR. EXIF-поворот применяется до детекции и задания координат."""
    try:
        with Image.open(BytesIO(photo)) as source:
            if source.format not in {"JPEG", "PNG"}:
                raise ApiError(415, "UNSUPPORTED_IMAGE", "Поддерживаются только JPEG и PNG")
            if source.width * source.height > max_pixels:
                raise ApiError(413, "IMAGE_TOO_LARGE", "Слишком большое разрешение фотографии")
            source.load()
            image = ImageOps.exif_transpose(source).convert("RGB")
            return np.ascontiguousarray(np.asarray(image)[:, :, ::-1])
    except Image.DecompressionBombError as error:
        raise ApiError(413, "IMAGE_TOO_LARGE", "Слишком большое разрешение фотографии") from error
    except (UnidentifiedImageError, OSError, ValueError) as error:
        raise ApiError(415, "UNSUPPORTED_IMAGE", "Не удалось прочитать фотографию") from error


def crop_field(image: np.ndarray, polygon: tuple[tuple[float, float], ...]) -> np.ndarray:
    """Выпрямляет область без изменения координат полигона в ответе клиенту."""
    points = np.asarray(polygon, dtype=np.float32)
    if points.shape != (4, 2) or not np.isfinite(points).all():
        raise ValueError("Для вырезания нужны четыре конечные точки")

    # Вершины идут по контуру; начинаем с верхней левой, затем вправо.
    center = points.mean(axis=0)
    angles = np.arctan2(points[:, 1] - center[1], points[:, 0] - center[0])
    points = points[np.argsort(angles)]
    points = np.roll(points, -np.argmin(points.sum(axis=1)), axis=0)
    if not cv2.isContourConvex(points):
        raise ValueError("Область поля должна быть выпуклым четырёхугольником")

    top_left, top_right, bottom_right, bottom_left = points
    width = max(np.linalg.norm(top_right - top_left), np.linalg.norm(bottom_right - bottom_left))
    height = max(np.linalg.norm(bottom_left - top_left), np.linalg.norm(bottom_right - top_right))
    width, height = round(width), round(height)
    if width < 2 or height < 2:
        raise ValueError("Область поля слишком мала для OCR")
    target = np.float32([[0, 0], [width - 1, 0], [width - 1, height - 1], [0, height - 1]])
    transform = cv2.getPerspectiveTransform(points, target)
    crop = cv2.warpPerspective(
        image, transform, (width, height), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE
    )
    # Модель обучена читать горизонтальные строки; направление 0/180 остаётся
    # неоднозначным, как в переданном примере инференса.
    return cv2.rotate(crop, cv2.ROTATE_90_CLOCKWISE) if height > width else crop
