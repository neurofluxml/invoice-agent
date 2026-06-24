"""Outbound Customer Service notification builder.

Pure/deterministic: takes the validated InvoiceData and renders both required
outputs — a human-readable summary and a structured JSON payload. No model call
here; formatting an already-extracted record doesn't need an LLM and shouldn't
burn tokens.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

from .schema import InvoiceData


def _money(v: float | None, currency: str | None) -> str:
    if v is None:
        return "—"
    cur = f" {currency}" if currency else ""
    return f"{v:,.2f}{cur}"


def build_summary_text(data: InvoiceData, *, duplicate_warning: bool) -> str:
    lines: list[str] = []
    lines.append("INVOICE READY FOR PROCESSING")
    lines.append("=" * 32)
    lines.append("")
    lines.append("Key details")
    lines.append(f"  Vendor:          {data.vendor_name or '—'}")
    inv = data.invoice_number or "NOT FOUND"
    src = f" (source: {data.invoice_number_source})" if data.invoice_number_source else ""
    lines.append(f"  Invoice #:       {inv}{src}")
    lines.append(f"  Customer PO:     {data.customer_po or '—'}")
    lines.append(f"  Customer acct:   {data.customer_account or '—'}")
    lines.append(f"  Invoice date:    {data.invoice_date or '—'}")
    lines.append(f"  Due date:        {data.due_date or '—'}")
    lines.append(f"  Terms:           {data.payment_terms or '—'}")
    lines.append(f"  Currency:        {data.currency or '—'}")
    lines.append("")
    lines.append("Amounts")
    lines.append(f"  Subtotal:        {_money(data.subtotal, data.currency)}")
    lines.append(f"  Total tax:       {_money(data.total_tax, data.currency)}")
    lines.append(f"  TOTAL DUE:       {_money(data.total_due, data.currency)}")

    if data.taxes:
        lines.append("")
        lines.append("Tax breakdown")
        for t in data.taxes:
            lines.append(
                f"  - {t.jurisdiction or '?'}: {t.tax_type or '?'} "
                f"on {_money(t.taxable_amount, data.currency)} "
                f"= {_money(t.tax_amount, data.currency)}"
            )

    if data.line_items:
        lines.append("")
        lines.append(f"Line items ({len(data.line_items)})")
        for li in data.line_items:
            lines.append(
                f"  - [{li.sku or '?'}] {(li.description or '').strip()[:60]} | "
                f"qty {li.quantity} x {_money(li.unit_price, None)} "
                f"= {_money(li.line_total, None)}"
            )

    if data.ship_to_sites:
        lines.append("")
        lines.append(f"Ship-to sites ({len(data.ship_to_sites)})")
        for s in data.ship_to_sites:
            lines.append(f"  - {s.site_label or '?'} ({s.cost_centre or 'no cc'})")
            if s.address:
                lines.append(f"      {s.address}")
            if s.delivery_window:
                lines.append(f"      window: {s.delivery_window}")

    notes = list(data.important_notes)
    if duplicate_warning:
        notes.insert(0, "DUPLICATE CHECK: vendor sent a preliminary quote in late "
                        "December; this is the actual invoice. Confirm no duplicate entry.")
    if notes:
        lines.append("")
        lines.append("Notes / action items")
        for n in notes:
            lines.append(f"  - {n}")

    lines.append("")
    lines.append(f"Generated {datetime.now(timezone.utc).isoformat(timespec='seconds')}")
    return "\n".join(lines)


def build_payload(data: InvoiceData, *, duplicate_warning: bool) -> dict:
    payload = data.model_dump()
    payload["meta"] = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "duplicate_warning": duplicate_warning,
        "ready_to_process": bool(data.invoice_number and data.total_due),
    }
    return payload


def payload_json(data: InvoiceData, *, duplicate_warning: bool) -> str:
    return json.dumps(build_payload(data, duplicate_warning=duplicate_warning), indent=2)
