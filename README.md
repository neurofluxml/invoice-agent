# Invoice-Intake Agent

A small Python agent (built on the [OpenAI Agents SDK](https://openai.github.io/openai-agents-python/))
that ingests an inbound email, reads its PDF invoice attachment — including a
field that only exists inside an **image** in the PDF — and produces a Customer
Service notification with both a human-readable summary and a structured JSON
payload.

## What it does

1. Loads the inbound email (local JSON file) and finds its PDF attachment.
2. **Tool 1 – `extract_invoice_data`**: reads the PDF text layer and renders
   page 1 to an image, then makes a single `gpt-5-mini` vision call to extract
   all invoice fields. The invoice number is printed inside an image in the
   header and is **not** in the text layer, so it is read from the rendered page.
3. **Tool 2 – `send_cs_notification`**: renders the summary + JSON payload and
   "sends" it by writing `outbound_email.txt` and `outbound_email.json`.

The agent makes exactly two tool calls, in order, then stops.

## Setup

Requires [uv](https://docs.astral.sh/uv/).

```bash
uv sync
cp .env.example .env      # then put your OPENAI_API_KEY in .env
```

## Run

```bash
uv run python main.py --email ./data/input_email.json
```

The PDF attachment is resolved automatically from the attachment name in the
email (expected next to the email file in `./data`). Override with `--pdf`:

```bash
uv run python main.py --email ./data/input_email.json --pdf ./data/Invoice.pdf
```

## Output

Written to `./output/` (override with `--output`):

| File | Contents |
|------|----------|
| `outbound_email.txt`  | Human-readable CS summary (sectioned) |
| `outbound_email.json` | Structured payload for downstream processing |

The console prints a one-line confirmation with invoice number and total due.

## Extracted fields

Vendor, invoice number (from image), invoice/due dates, payment terms, currency,
customer PO + account, subtotal / tax / total, full line-item table, per-
jurisdiction tax breakdown, multi-site ship-to allocation, and important notes
(including a duplicate-quote warning lifted from the email).

## Model & usage notes

- Only `gpt-5-mini` is used (`gpt-5-nano` has no vision; the assignment permits
  either, this picks the one that can read the image).
- **One** model call per run. Text extraction, PNG rendering, JSON formatting,
  and the duplicate check are deterministic and use no tokens. A regex fallback
  recovers the invoice number from text if the vision pass ever misses it.
- The email/PDF contents are treated as input data and are not embedded in this
  README or in code comments.

## Project layout

```
main.py                         CLI entrypoint
src/invoice_agent/
  agent.py        Agents-SDK agent + the two function tools
  extraction.py   single gpt-5-mini vision+text extraction call
  pdf_utils.py    text-layer extraction + page rendering
  email_loader.py inbound email parsing
  notify.py       summary + JSON payload builders
  schema.py       Pydantic models for the invoice payload
data/             sample email + invoice
output/           generated notifications (gitignored)
```

## Error handling

Missing email/PDF, unreadable or empty PDF, missing attachment, and a missing
`OPENAI_API_KEY` each produce a single clear error line and a non-zero exit code.
