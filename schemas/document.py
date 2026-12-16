"""Document list / detail schemas."""

from datetime import datetime

from pydantic import BaseModel, Field

from models.enums import DocumentStatus, DocumentType


class DocumentOut(BaseModel):
    id: str
    original_filename: str
    mime_type: str
    file_size: int
    sha256_hash: str
    document_type: DocumentType
    processing_status: DocumentStatus
    processing_error: str | None = None
    page_count: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class DocumentListQuery(BaseModel):
    status: DocumentStatus | None = None
    document_type: DocumentType | None = None
    search: str | None = Field(default=None, max_length=256)
    limit: int = Field(default=25, ge=1, le=100)
    offset: int = Field(default=0, ge=0)


class DocumentStatusOut(BaseModel):
    id: str
    processing_status: DocumentStatus
    document_type: DocumentType
    attempts: int = 0


__all__ = ["DocumentOut", "DocumentListQuery", "DocumentStatusOut"]
