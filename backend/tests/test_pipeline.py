from io import BytesIO
from unittest.mock import Mock

import pytest
from PIL import Image, ImageDraw

from app.core.exceptions import ApiError
from app.cv.detector import Detection
from app.cv.pipeline import RecognitionPipeline


@pytest.fixture
def photo():
    image = Image.new("RGB", (100, 60), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((10, 5, 90, 20), fill="red")
    draw.rectangle((10, 35, 80, 53), fill="blue")
    data = BytesIO()
    image.save(data, format="PNG")
    return data.getvalue()


@pytest.fixture
def pipeline(settings):
    pipeline = RecognitionPipeline(settings)
    pipeline.detector = Mock()
    pipeline.recognizer = Mock()
    return pipeline


def test_small_region_does_not_shift_ocr_results(pipeline, photo):
    detections = [
        Detection("article", ((10, 5), (90, 5), (90, 20), (10, 20))),
        Detection("unknown", ((10, 22), (11, 22), (11, 28), (10, 28))),
        Detection("number", ((10, 35), (80, 35), (80, 53), (10, 53))),
    ]
    pipeline.detector.detect.return_value = detections
    pipeline.recognizer.recognize_text.return_value = ["КМ.01", "0007"]

    size, fields = pipeline.recognize_photo(photo)

    assert (size.width, size.height) == (100, 60)
    first, last = pipeline.recognizer.recognize_text.call_args.args[0]
    assert first[5, 5].tolist() == [0, 0, 255]
    assert last[5, 5].tolist() == [255, 0, 0]
    assert [field.detection for field in fields] == detections
    assert [field.text for field in fields] == ["КМ.01", None, "0007"]


def test_no_fields_stops_before_ocr(pipeline, photo):
    pipeline.detector.detect.return_value = []

    with pytest.raises(ApiError) as error:
        pipeline.recognize_photo(photo)

    assert error.value.status_code == 422
    assert error.value.code == "NO_FIELDS_DETECTED"
    pipeline.recognizer.recognize_text.assert_not_called()
