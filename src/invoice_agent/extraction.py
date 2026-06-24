"""Invoice extraction via a single targeted gpt-5-mini call.

Design choices driven by the usage-limit constraint in the assignment:

  * ONE model call does everything. We send the PDF text layer (trimmed) plus a
    rendered PNG of page 1 in the same request. The text layer carries the line
    items / taxes / sites; the image carries the invoice number. No retry loops,
    no multi-pass agents re-reading the same document.
  * We force JSON via response_format and validate with Pydantic. If the model
    misses the invoice number, a deterministic regex fallback scans the text
    layer (cheap insurance, zero extra tokens).
  * Email context (subnet of useful fields) is passed as plain text so the model
    can pick up the duplicate-quote warning and PO confirmation.
"""

from __future__ import annotations

import json
import re

from openai import OpenAI

from .pdf_utils import page_png_data_url
from .schema import InvoiceData

# Only these two are permitted by the assignment. mini handles vision; nano does not.
EXTRACTION_MODEL = "gpt-5-mini"

# Hard cap on how much text we ship to the model. The sample invoice is ~6k
# chars; we keep headroom but refuse to dump arbitrarily large documents.
MAX_TEXT_CHARS = 16_000

_SYSTEM = (
    "You are an invoice data-extraction engine. You are given the text layer of "
    "a vendor invoice PDF, a rendered image of its first page, and the inbound "
    "email it arrived with. Extract the requested fields accurately. The invoice "
    "number is printed inside an image in the page header and is NOT in the text "
    "layer, so read it from the supplied page image. Return ONLY a JSON object "
    "that matches the provided schema. Use null for fields you cannot find. Do "
    "not invent values."
)

# Compact field guide embedded in the user turn so the model knows the exact keys.
_SCHEMA_HINT = """Return JSON with exactly these keys:
{
  "vendor_name", "invoice_number", "invoice_date", "due_date", "payment_terms",
  "currency", "customer_po", "customer_account",
  "subtotal", "total_tax", "total_due",
  "line_items": [{"sku","description","quantity","unit_price","line_total"}],
  "taxes": [{"jurisdiction","tax_type","taxable_amount","tax_amount"}],
  "ship_to_sites": [{"site_label","address","cost_centre","delivery_window","receiving_notes"}],
  "important_notes": [string],
  "invoice_number_source": "pdf_image" | "pdf_text" | "not_found"
}
Numbers must be plain numbers (no currency symbols or thousands separators)."""

_INVOICE_NO_RE = re.compile(r"\b(?:NBX|INV)[-\s]?[A-Z0-9-]{4,}\b", re.IGNORECASE)


def _regex_invoice_number(text: str) -> str | None:
    m = _INVOICE_NO_RE.search(text)
    return m.group(0).strip() if m else None


def extract_invoice(
    client: OpenAI,
    pdf_path: str,
    pdf_text: str,
    email_context: str,
) -> InvoiceData:
    """Run the single extraction call and return a validated InvoiceData."""
    trimmed = pdf_text[:MAX_TEXT_CHARS]
    image_url = page_png_data_url(pdf_path, page_index=0, dpi=150)

    user_content = [
        {"type": "text", "text": _SCHEMA_HINT},
        {"type": "text", "text": f"--- INBOUND EMAIL ---\n{email_context}"},
        {"type": "text", "text": f"--- PDF TEXT LAYER ---\n{trimmed}"},
        {
            "type": "text",
            "text": "--- PAGE 1 IMAGE (read the invoice number from here) ---",
        },
        {"type": "image_url", "image_url": {"url": image_url}},
    ]

    resp = client.chat.completions.create(
        model=EXTRACTION_MODEL,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": _SYSTEM},
            {"role": "user", "content": user_content},
        ],
    )

    raw = resp.choices[0].message.content or "{}"
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Model did not return valid JSON: {exc}\n{raw[:500]}") from exc

    data = InvoiceData.model_validate(payload)

    # Deterministic fallback: if the vision pass missed the invoice number,
    # try the text layer (covers the case where it leaks into text on a re-export).
    if not data.invoice_number:
        fallback = _regex_invoice_number(pdf_text)
        if fallback:
            data.invoice_number = fallback
            data.invoice_number_source = "pdf_text"
        else:
            data.invoice_number_source = "not_found"

    return data
