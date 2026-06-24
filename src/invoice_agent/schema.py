"""Typed schema for the structured invoice payload.

Keeping this as Pydantic models gives us (a) a single source of truth for the
fields the assignment asks for, (b) validation when the model returns JSON, and
(c) a clean `.model_dump()` for the downstream payload.
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class LineItem(BaseModel):
    sku: str | None = None
    description: str | None = None
    quantity: float | None = None
    unit_price: float | None = None
    line_total: float | None = None


class TaxLine(BaseModel):
    jurisdiction: str | None = None
    tax_type: str | None = None
    taxable_amount: float | None = None
    tax_amount: float | None = None


class ShipToSite(BaseModel):
    site_label: str | None = None
    address: str | None = None
    cost_centre: str | None = None
    delivery_window: str | None = None
    receiving_notes: str | None = None


class InvoiceData(BaseModel):
    vendor_name: str | None = None
    invoice_number: str | None = Field(
        default=None,
        description="May only appear inside an image on page 1; must still be filled.",
    )
    invoice_date: str | None = None
    due_date: str | None = None
    payment_terms: str | None = None
    currency: str | None = None
    customer_po: str | None = None
    customer_account: str | None = None

    subtotal: float | None = None
    total_tax: float | None = None
    total_due: float | None = None

    line_items: list[LineItem] = Field(default_factory=list)
    taxes: list[TaxLine] = Field(default_factory=list)
    ship_to_sites: list[ShipToSite] = Field(default_factory=list)

    important_notes: list[str] = Field(default_factory=list)

    # Provenance: which fields came from the image vs. the text layer.
    invoice_number_source: str | None = Field(
        default=None, description="'pdf_image', 'pdf_text', or 'not_found'"
    )
