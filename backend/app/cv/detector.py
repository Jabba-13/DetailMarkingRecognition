"""Обученный YOLO11n OBB: поля article, number и unknown."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

# Избегаем загрузку numpy
if TYPE_CHECKING:
    import numpy as np

from app.core.config import Settings


@dataclass(frozen=True)
class Detection:
    field: str
    polygon: tuple[tuple[float, float], ...]


class FieldDetector:
    def __init__(self, settings: Settings):
        # Проверяем путь до импорта YOLO: библиотека не должна искать веса в сети.
        if not settings.WEIGHTS_PATH_YOLO.is_file():
            raise FileNotFoundError(f"Нет весов YOLO: {settings.WEIGHTS_PATH_YOLO}")
        import torch
        from ultralytics import YOLO

        torch.set_num_threads(settings.ML_CPU_THREADS)
        self.settings = settings
        self.model = YOLO(str(settings.WEIGHTS_PATH_YOLO), task="obb")
        if self.model.task != "obb" or self.model.names != {
            0: "article",
            1: "number",
            2: "unknown",
        }:
            raise ValueError("Нужны обученные OBB-веса с классами article, number, unknown")

    def detect(self, image: np.ndarray) -> list[Detection]:
        import cv2
        import numpy as np

        result = self.model.predict(
            image,
            device=self.settings.YOLO_DEVICE,
            conf=self.settings.YOLO_CONFIDENCE,
            imgsz=self.settings.YOLO_IMAGE_SIZE,
            max_det=self.settings.YOLO_MAX_DETECTIONS,
            verbose=False,
            save=False,
        )[0]
        if result.obb is None:
            return []
        height, width = image.shape[:2]
        polygons = result.obb.xyxyxyxy.cpu().numpy()
        classes = result.obb.cls.cpu().numpy()
        detections = []
        for polygon, class_id in zip(polygons, classes, strict=True):
            # Ultralytics уже возвращает пиксели исходного снимка, а не imgsz.
            polygon = np.asarray(polygon, dtype=np.float32).copy()
            if not np.isfinite(polygon).all():
                continue
            polygon[:, 0] = polygon[:, 0].clip(0, width)
            polygon[:, 1] = polygon[:, 1].clip(0, height)
            if not cv2.isContourConvex(polygon) or cv2.contourArea(polygon) < 1:
                continue
            
            detections.append(
                Detection(
                    field=self.model.names[int(class_id)],
                    polygon=tuple((float(x), float(y)) for x, y in polygon),
                )
            )
        return sorted(
            detections,
            key=lambda item: (min(y for _, y in item.polygon), min(x for x, _ in item.polygon)),
        )
