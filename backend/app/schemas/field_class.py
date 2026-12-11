"""Справочник классов полей для формы распознавания."""

from pydantic import BaseModel, ConfigDict, Field


class FieldClassItem(BaseModel):
    model_config = ConfigDict(from_attributes=True, frozen=True)

    id: int = Field(gt=0)
    name: str


class FieldClassList(BaseModel):
    items: list[FieldClassItem]
    unknown_class_id: int = Field(gt=0)
