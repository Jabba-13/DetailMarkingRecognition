"""Справочник для полей формы, включая класс для ручного добавления."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request

from app.api.dependencies import current_user
from app.schemas.auth import CurrentUser
from app.schemas.field_class import FieldClassList

router = APIRouter(prefix="/field-classes", tags=["recognition"])


@router.get("", response_model=FieldClassList, dependencies=[Depends(current_user)])
def field_classes(request: Request):
    return request.app.state.recognition.get_field_classes()
