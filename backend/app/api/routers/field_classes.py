"""Справочник для полей формы, включая класс для ручного добавления."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request

from app.api.dependencies import current_user
from app.schemas.auth import CurrentUser
from app.schemas.field_class import FieldClassList

router = APIRouter(prefix="/field-classes", tags=["recognition"])


@router.get("", response_model=FieldClassList)
def field_classes(request: Request, user: Annotated[CurrentUser, Depends(current_user)]):
    return request.app.state.recognition.get_field_classes()
