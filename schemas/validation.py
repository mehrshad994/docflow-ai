"""Validation, duplicate and approval schemas."""

from datetime import datetime

from pydantic import BaseModel, Field

from models.enums import ApprovalStatus, DuplicateLevel, ValidationStatus


class ValidationResultOut(BaseModel):
    id: str
    validation_type: str
    field: str | None = None
    status: ValidationStatus
    expected_value: str | None = None
    actual_value: str | None = None
    message: str | None = None
    details: dict | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class ValidationSummaryOut(BaseModel):
    document_id: str
    is_valid: bool
    passed: int
    failed: int
    warnings: int
    missing: int
    duplicate_level: DuplicateLevel | None = None
    checks: list[ValidationResultOut] = []


class DuplicateCheckOut(BaseModel):
    document_id: str
    duplicate_level: DuplicateLevel
    matched_document_id: str | None = None
    matched_invoice_number: str | None = None
    reason: str


class ApprovalIn(BaseModel):
    status: ApprovalStatus
    comment: str | None = Field(default=None, max_length=2000)


class ApprovalOut(BaseModel):
    id: str
    document_id: str
    reviewer_id: str
    status: ApprovalStatus
    comment: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


__all__ = [
    "ValidationResultOut",
    "ValidationSummaryOut",
    "DuplicateCheckOut",
    "ApprovalIn",
    "ApprovalOut",
]
