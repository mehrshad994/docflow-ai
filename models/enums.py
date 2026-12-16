"""Enumerations shared by ORM models and API schemas.

They are rendered as VARCHAR + CHECK constraints (``native_enum=False``) so the
schema behaves identically on PostgreSQL and SQLite (tests).
"""

import enum


class Role(enum.StrEnum):
    OWNER = "owner"
    ADMIN = "admin"
    FINANCE_MANAGER = "finance_manager"
    ACCOUNTANT = "accountant"
    REVIEWER = "reviewer"
    VIEWER = "viewer"


class DocumentStatus(enum.StrEnum):
    UPLOADED = "uploaded"
    QUEUED = "queued"
    PROCESSING = "processing"
    EXTRACTED = "extracted"
    VALIDATING = "validating"
    NEEDS_REVIEW = "needs_review"
    APPROVED = "approved"
    REJECTED = "rejected"
    FAILED = "failed"
    ARCHIVED = "archived"


class DocumentType(enum.StrEnum):
    PURCHASE_INVOICE = "purchase_invoice"
    SALES_INVOICE = "sales_invoice"
    PURCHASE_ORDER = "purchase_order"
    RECEIPT = "receipt"
    CREDIT_NOTE = "credit_note"
    DELIVERY_NOTE = "delivery_note"
    UNKNOWN = "unknown"


class ValidationStatus(enum.StrEnum):
    PASSED = "passed"
    FAILED = "failed"
    WARNING = "warning"
    MISSING = "missing"


class ValidationType(enum.StrEnum):
    REQUIRED_FIELD = "required_field"
    DATE_FORMAT = "date_format"
    POSITIVE_AMOUNT = "positive_amount"
    LINE_ITEM_MATH = "line_item_math"
    SUBTOTAL = "subtotal"
    TAX = "tax"
    TOTAL = "total"
    CURRENCY = "currency"
    SUPPLIER = "supplier"
    DUPLICATE = "duplicate"


class DuplicateLevel(enum.StrEnum):
    EXACT = "exact_duplicate"
    POSSIBLE = "possible_duplicate"
    NONE = "no_duplicate_found"


class ApprovalStatus(enum.StrEnum):
    PENDING_REVIEW = "pending_review"
    APPROVED = "approved"
    REJECTED = "rejected"
    NEEDS_CORRECTION = "needs_correction"


class JobStatus(enum.StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    DEAD = "dead"


class JobType(enum.StrEnum):
    PROCESS_DOCUMENT = "process_document"


__all__ = [
    "Role",
    "DocumentStatus",
    "DocumentType",
    "ValidationStatus",
    "ValidationType",
    "DuplicateLevel",
    "ApprovalStatus",
    "JobStatus",
    "JobType",
]
