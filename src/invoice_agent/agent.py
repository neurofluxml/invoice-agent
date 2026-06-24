"""The invoice-intake agent, built on the OpenAI Agents SDK.

The agent owns two tools, exactly as the assignment specifies:

  1. extract_invoice_data  -> loads the PDF, runs the vision+text extraction,
                              returns structured JSON.
  2. send_cs_notification  -> renders the summary + payload and "sends" it by
                              writing two files to ./output (the stand-in for a
                              real notification transport).

The agent is run with a tight instruction so it makes exactly two tool calls in
order and then stops — no loops, no re-extraction. State that the tools need but
the model shouldn't see (file paths, the OpenAI client) is held in a module-level
context object set by main(), so it never enters the prompt.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from agents import Agent, Runner, function_tool
from openai import OpenAI

from .email_loader import email_context_text
from .extraction import extract_invoice
from .notify import build_summary_text, payload_json
from .schema import InvoiceData


@dataclass
class RunContext:

    client: OpenAI
    pdf_path: str
    pdf_text: str
    email: dict
    output_dir: Path
    last_extraction: InvoiceData | None = field(default=None)


_CTX: RunContext | None = None


def set_context(ctx: RunContext) -> None:
    global _CTX
    _CTX = ctx


def _ctx() -> RunContext:
    if _CTX is None:
        raise RuntimeError("RunContext not set before agent run.")
    return _CTX


@function_tool
def extract_invoice_data() -> str:
    """Load the invoice PDF and extract all structured fields (including the
    invoice number embedded in the page-1 image). Returns a JSON string of the
    extracted invoice data. Call this first."""
    ctx = _ctx()
    email_ctx = email_context_text(ctx.email)
    data = extract_invoice(
        client=ctx.client,
        pdf_path=ctx.pdf_path,
        pdf_text=ctx.pdf_text,
        email_context=email_ctx,
    )
    ctx.last_extraction = data
    return data.model_dump_json()


def _duplicate_warning_present(email: dict) -> bool:
    body = email_context_text(email).lower()
    return "duplicat" in body or "preliminary quote" in body


@function_tool
def send_cs_notification() -> str:
    """Generate the Customer Service notification (human-readable summary plus a
    structured JSON payload) and send it by writing outbound_email.txt and
    outbound_email.json to the output directory. Call this after extraction."""
    ctx = _ctx()
    if ctx.last_extraction is None:
        return "ERROR: no extracted data available; call extract_invoice_data first."

    dup = _duplicate_warning_present(ctx.email)
    summary = build_summary_text(ctx.last_extraction, duplicate_warning=dup)
    payload = payload_json(ctx.last_extraction, duplicate_warning=dup)

    ctx.output_dir.mkdir(parents=True, exist_ok=True)
    txt_path = ctx.output_dir / "outbound_email.txt"
    json_path = ctx.output_dir / "outbound_email.json"
    txt_path.write_text(summary, encoding="utf-8")
    json_path.write_text(payload, encoding="utf-8")

    return f"Notification sent. Wrote {txt_path.name} and {json_path.name}."


INSTRUCTIONS = (
    "You are an invoice-intake assistant. Process exactly one inbound invoice by "
    "making two tool calls, in order:\n"
    "1. Call extract_invoice_data once to read the PDF and pull structured fields.\n"
    "2. Call send_cs_notification once to deliver the Customer Service message.\n"
    "Do not call any tool more than once. Do not re-extract. After the "
    "notification is sent, reply with a one-line confirmation including the "
    "invoice number and total due."
)


def build_agent() -> Agent:
    return Agent(
        name="InvoiceIntakeAgent",
        instructions=INSTRUCTIONS,
        model="gpt-5-mini",
        tools=[extract_invoice_data, send_cs_notification],
    )


def run_agent(agent: Agent) -> str:
    result = Runner.run_sync(
        agent,
        input="An invoice email has arrived. Process it.",
    )
    return result.final_output
