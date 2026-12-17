"""Dashboard statistics schema."""

from decimal import Decimal

from pydantic import BaseModel


class DashboardOut(BaseModel):
    total_documents: int
    processed_documents: int
    pending_reviews: int
    failed_documents: int
    duplicate_warnings: int
    validation_errors: int
    approved_documents: int
    total_invoice_amount: Decimal | None = None
    currency: str | None = None
    recent_activity: list[dict] = []


__all__ = ["DashboardOut"]
