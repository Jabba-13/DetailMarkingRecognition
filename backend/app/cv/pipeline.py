"""Фото → YOLO OBB → выровненные вырезки → кириллический OCR."""

import os
from dataclasses import dataclass

from app.core.config import Settings
from app.core.exceptions import ApiError
from app.cv.detector import Detection, FieldDetector
from app.cv.recognizer import TextRecognizer
from app.schemas.recognition import ImageSize


@dataclass(frozen=True)
class RecognizedField:
    detection: Detection
    text: str | None


class RecognitionPipeline:
    def __init__(self, settings: Settings):
        self.settings = settings

    def load(self) -> None:
        import numpy as np

        # Устанавливается до импорта библиотек; все модели только локальные.
        os.environ["YOLO_OFFLINE"] = str(self.settings.YOLO_OFFLINE).lower()
        os.environ["YOLO_AUTOINSTALL"] = str(self.settings.YOLO_AUTOINSTALL).lower()
        os.environ["YOLO_CONFIG_DIR"] = str(self.settings.YOLO_CONFIG_DIR)
        os.environ["PADDLE_PDX_CACHE_HOME"] = str(self.settings.PADDLE_PDX_CACHE_HOME)
        os.environ["PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK"] = str(
            self.settings.PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK
        )
        self.detector = FieldDetector(self.settings)
        self.recognizer = TextRecognizer(self.settings)
        # Первый запрос не должен тратить время на инициализацию инференса.
        self.detector.detect(np.zeros((128, 128, 3), dtype=np.uint8))
        self.recognizer.recognize_text([np.zeros((48, 320, 3), dtype=np.uint8)])

    def recognize_photo(self, photo: bytes) -> tuple[ImageSize, tuple[RecognizedField, ...]]:
        from app.services.crop_fields import crop_field, decode_photo

        image = decode_photo(photo, self.settings.MAX_IMAGE_PIXELS)
        detections = self.detector.detect(image)
        if not detections:
            raise ApiError(
                422, "NO_FIELDS_DETECTED", "Поля маркировки не найдены. Повторите съёмку."
            )
        crops, crop_indices = [], []
        texts = [None] * len(detections)
        for index, detection in enumerate(detections):
            try:
                crop = crop_field(image, detection.polygon)
            except ValueError:
                # Слишком маленькая область остаётся в форме с пустым текстом.
                continue
            crops.append(crop)
            crop_indices.append(index)
        recognized = self.recognizer.recognize_text(crops)
        for index, text in zip(crop_indices, recognized, strict=True):
            texts[index] = text
        fields = tuple(
            RecognizedField(detection, text)
            for detection, text in zip(detections, texts, strict=True)
        )
        height, width = image.shape[:2]
        return ImageSize(width=width, height=height), fields
