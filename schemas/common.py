"""Shared API schema primitives."""

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: Any | None = None


class ErrorOut(BaseModel):
    error: ErrorDetail


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int


class OkOut(BaseModel):
    ok: bool = True
    message: str | None = None


class IdName(BaseModel):
    id: str
    name: str = Field(min_length=1, max_length=255)


__all__ = ["ErrorDetail", "ErrorOut", "OkOut", "Page", "IdName"]
