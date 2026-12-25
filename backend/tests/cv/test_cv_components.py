import os
import sys
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest
from PIL import Image

from app.core.exceptions import ApiError
from app.cv.detector import Detection, FieldDetector
from app.cv.pipeline import RecognitionPipeline
from app.cv.recognizer import TextRecognizer
from app.services.crop_fields import crop_field, decode_photo


@pytest.fixture
def photo():
    return np.zeros((60, 100, 3), dtype=np.uint8)


@pytest.fixture
def yolo(settings, monkeypatch, tmp_path):
    weights = tmp_path / "weights.pt"
    weights.touch()
    monkeypatch.setattr(settings, "WEIGHTS_PATH_YOLO", weights)
    model = Mock(task="obb", names={0: "article", 1: "number", 2: "unknown"})
    monkeypatch.setitem(sys.modules, "torch", Mock())
    monkeypatch.setitem(
        sys.modules, "ultralytics", SimpleNamespace(YOLO=Mock(return_value=model))
    )
    return model


def predictions(model, polygons, classes):
    obb = Mock()
    obb.xyxyxyxy.cpu.return_value.numpy.return_value = np.asarray(polygons)
    obb.cls.cpu.return_value.numpy.return_value = np.asarray(classes)
    model.predict.return_value = [SimpleNamespace(obb=obb)]
    return obb


def test_missing_detector_weights(settings, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "WEIGHTS_PATH_YOLO", tmp_path / "missing.pt")
    with pytest.raises(FileNotFoundError, match="missing.pt"):
        FieldDetector(settings)


@pytest.mark.parametrize(
    "attribute, value", [("task", "detect"), ("names", {0: "number"})]
)
def test_incompatible_detector(settings, yolo, attribute, value):
    setattr(yolo, attribute, value)
    with pytest.raises(ValueError, match="OBB"):
        FieldDetector(settings)


def test_empty_obb(settings, yolo, photo):
    yolo.predict.return_value = [SimpleNamespace(obb=None)]
    assert FieldDetector(settings).detect(photo) == []


def test_field_reading_order(settings, yolo, photo):
    left = ((2, 4), (32, 4), (32, 14), (2, 14))
    right = ((50, 4), (75, 4), (75, 14), (50, 14))
    bottom = ((1, 25), (40, 25), (40, 36), (1, 36))
    predictions(yolo, [bottom, right, left], [1, 2, 0])
    assert FieldDetector(settings).detect(photo) == [
        Detection("article", left),
        Detection("unknown", right),
        Detection("number", bottom),
    ]


def test_clip_to_image(settings, yolo, photo):
    polygon = ((-1, -2), (104, -2), (104, 67), (-1, 67))
    obb = predictions(yolo, [polygon], [0])
    assert FieldDetector(settings).detect(photo) == [
        Detection("article", ((0, 0), (100, 0), (100, 60), (0, 60)))
    ]
    np.testing.assert_array_equal(obb.xyxyxyxy.cpu().numpy(), [polygon])


@pytest.mark.parametrize(
    "bad",
    [
        ((0, 0), (np.nan, 0), (8, 8), (0, 8)),
        ((0, 0), (8, 8), (8, 0), (0, 8)),
        ((0, 0), (0.5, 0), (0.5, 0.5), (0, 0.5)),
    ],
)
def test_invalid_box_preserves_neighbor(settings, yolo, photo, bad):
    valid = ((1, 2), (8, 2), (8, 6), (1, 6))
    predictions(yolo, [bad, valid], [0, 1])
    assert FieldDetector(settings).detect(photo) == [Detection("number", valid)]


def test_incomplete_ocr_files(settings, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "WEIGHTS_PATH_PADDLE", tmp_path)
    (tmp_path / "inference.json").touch()
    with pytest.raises(FileNotFoundError, match="inference.pdiparams"):
        TextRecognizer(settings)


@pytest.fixture
def reader(settings, tmp_path, monkeypatch):
    for name in ("inference.json", "inference.pdiparams", "inference.yml"):
        (tmp_path / name).touch()
    monkeypatch.setattr(settings, "WEIGHTS_PATH_PADDLE", tmp_path)
    monkeypatch.setitem(
        sys.modules, "paddleocr", SimpleNamespace(TextRecognition=Mock())
    )
    return TextRecognizer(settings)


@pytest.mark.parametrize("text, score", [(None, 0.9), ("0007", np.nan), ("7", np.inf)])
def test_bad_ocr_response(reader, photo, text, score):
    reader.model.predict.return_value = [
        SimpleNamespace(json={"res": {"rec_text": text, "rec_score": score}})
    ]
    with pytest.raises(RuntimeError, match="Некорректный результат OCR"):
        reader.recognize_text([photo])


def test_ocr_threshold(reader, photo):
    limit = reader.settings.OCR_MIN_SCORE
    reader.model.predict.return_value = [
        SimpleNamespace(json={"res": {"rec_text": "А.007", "rec_score": score}})
        for score in (limit, limit - 0.01)
    ]
    assert reader.recognize_text([photo, photo]) == ["А.007", None]


def test_local_warmup(settings, yolo, reader, monkeypatch):
    for name in (
        "YOLO_OFFLINE",
        "YOLO_AUTOINSTALL",
        "YOLO_CONFIG_DIR",
        "PADDLE_PDX_CACHE_HOME",
        "PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK",
    ):
        monkeypatch.setenv(name, "unused")
    yolo.predict.return_value = [SimpleNamespace(obb=None)]
    reader.model.predict.return_value = [
        SimpleNamespace(json={"res": {"rec_text": "", "rec_score": 0.0}})
    ]
    pipeline = RecognitionPipeline(settings)
    pipeline.load()
    assert os.environ["YOLO_OFFLINE"] == "true"
    assert os.environ["YOLO_AUTOINSTALL"] == "false"
    assert os.environ["PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK"] == "True"
    yolo.predict.assert_called_once()
    reader.model.predict.assert_called_once()
    assert yolo.predict.call_args.args[0].shape == (128, 128, 3)
    assert reader.model.predict.call_args.kwargs["input"][0].shape == (48, 320, 3)


def test_gif_rejected():
    stream = BytesIO()
    Image.new("RGB", (4, 4)).save(stream, "GIF")
    with pytest.raises(ApiError) as error:
        decode_photo(stream.getvalue(), 100)
    assert (error.value.status_code, error.value.code) == (415, "UNSUPPORTED_IMAGE")


def test_decompression_limit(monkeypatch):
    stream = BytesIO()
    Image.new("RGB", (10, 10)).save(stream, "PNG")
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 25)
    with pytest.raises(ApiError) as error:
        decode_photo(stream.getvalue(), 1000)
    assert (error.value.status_code, error.value.code) == (413, "IMAGE_TOO_LARGE")


@pytest.mark.parametrize(
    "points",
    [
        ((0, 0), (10, 0), (0, 8)),
        ((0, 0), (10, 0), (10, np.inf), (0, 8)),
    ],
)
def test_invalid_crop_points(photo, points):
    with pytest.raises(ValueError, match="четыре"):
        crop_field(photo, points)
