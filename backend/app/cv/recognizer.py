"""Кириллический PP-OCRv5_mobile_rec: чтение уже вырезанных строк."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import numpy as np

from app.core.config import Settings


class TextRecognizer:
    def __init__(self, settings: Settings):
        model_dir = settings.WEIGHTS_PATH_PADDLE
        for name in ("inference.json", "inference.pdiparams", "inference.yml"):
            if not (model_dir / name).is_file():
                raise FileNotFoundError(f"Нет файла OCR: {model_dir / name}")
        from paddleocr import TextRecognition

        self.settings = settings
        self.model = TextRecognition(
            model_name="cyrillic_PP-OCRv5_mobile_rec",
            model_dir=str(model_dir.resolve()),
            device=settings.PADDLE_DEVICE,
            cpu_threads=settings.ML_CPU_THREADS,
            enable_mkldnn=False,
        )

    def recognize_text(self, crops: list[np.ndarray]) -> list[str | None]:
        if not crops:
            return []
        predictions = list(self.model.predict(input=crops, batch_size=self.settings.OCR_BATCH_SIZE))
        if len(predictions) != len(crops):
            raise RuntimeError("OCR вернул другое число строк")
        texts = []
        for prediction in predictions:
            result = prediction.json["res"]
            text, score = result["rec_text"], float(result["rec_score"])
            if not isinstance(text, str) or not math.isfinite(score):
                raise RuntimeError("Некорректный результат OCR")
            # Никаких int(), замены похожих букв или удаления пунктуации.
            readable = bool(text.strip()) and score >= self.settings.OCR_MIN_SCORE
            texts.append(text if readable else None)
        return texts
