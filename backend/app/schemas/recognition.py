"""Результат распознавания в координатах исходной фотографии."""

import math
from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator, model_validator

Coordinate = Annotated[float, Field(ge=0, allow_inf_nan=False)]
Point = tuple[Coordinate, Coordinate]


class ImageSize(BaseModel):
    model_config = ConfigDict(frozen=True)

    width: int = Field(gt=0)
    height: int = Field(gt=0)


class DetectedField(BaseModel):
    model_config = ConfigDict(frozen=True)

    field_class_id: int = Field(gt=0)
    suggested_text: str | None
    polygon: tuple[Point, ...] = Field(min_length=3)


class RecognitionResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    recognition_id: UUID
    expires_at: datetime
    image: ImageSize
    detected_fields: tuple[DetectedField, ...] = Field(min_length=1)


def validate_polygon(points: tuple[Point, ...]) -> tuple[Point, ...]:
    """Простой полигон: без повторных вершин, пересечений и нулевой площади."""
    if len(set(points)) != len(points):
        raise ValueError("Вершины полигона не должны повторяться")
    scale = max(1, *(coordinate for point in points for coordinate in point))
    normalized = [(x / scale, y / scale) for x, y in points]

    def cross(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    def on_segment(a, b, point):
        return (
            cross(a, b, point) == 0
            and min(a[0], b[0]) <= point[0] <= max(a[0], b[0])
            and min(a[1], b[1]) <= point[1] <= max(a[1], b[1])
        )

    edges = list(zip(normalized, normalized[1:] + normalized[:1], strict=True))
    area = math.fsum(a[0] * b[1] - b[0] * a[1] for a, b in edges)
    if area == 0:
        raise ValueError("Площадь полигона должна быть ненулевой")
    for i, (a, b) in enumerate(edges):
        for j in range(i + 1, len(edges)):
            if j == i + 1 or (i == 0 and j == len(edges) - 1):
                continue
            c, d = edges[j]
            abc, abd, cda, cdb = cross(a, b, c), cross(a, b, d), cross(c, d, a), cross(c, d, b)
            intersects = ((abc < 0 < abd) or (abd < 0 < abc)) and (
                (cda < 0 < cdb) or (cdb < 0 < cda)
            )
            if intersects or any(
                (on_segment(a, b, c), on_segment(a, b, d), on_segment(c, d, a), on_segment(c, d, b))
            ):
                raise ValueError("Полигон не должен иметь самопересечений")
    return points


class VerifiedField(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    field_class_id: int = Field(gt=0)
    confirmed_text: str = Field(min_length=1, max_length=4096)
    polygon: tuple[Point, ...] = Field(min_length=3, max_length=256)

    @field_validator("confirmed_text")
    @classmethod
    def nonempty_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Подтверждённый текст не должен быть пустым")
        return value

    @field_validator("polygon")
    @classmethod
    def valid_polygon(cls, value: tuple[Point, ...]) -> tuple[Point, ...]:
        return validate_polygon(value)


class ConfirmRecognition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmed: StrictBool
    verified_fields: tuple[VerifiedField, ...] = Field(min_length=1, max_length=200)

    @field_validator("confirmed")
    @classmethod
    def explicit_confirmation(cls, value: bool) -> bool:
        if not value:
            raise ValueError("Нужно подтвердить корректность результата")
        return value


class SavedRecognition(BaseModel):
    recognition_id: UUID
    photo_id: UUID
    status: Literal["saved"] = "saved"
    created_at: datetime


class RecognitionHistoryItem(BaseModel):
    number: int = Field(gt=0)
    created_at: datetime
    text: str | None


class RecognitionHistory(BaseModel):
    items: list[RecognitionHistoryItem]


class ExportDatasetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date_from: date
    date_to: date

    @model_validator(mode="after")
    def valid_period(self):
        if self.date_from > self.date_to:
            raise ValueError("Начало периода не может быть позже окончания")
        if self.date_from == date.min:
            raise ValueError("Дата начала выходит за поддерживаемый диапазон")
        if self.date_to == date.max:
            raise ValueError("Дата окончания выходит за поддерживаемый диапазон")
        return self
