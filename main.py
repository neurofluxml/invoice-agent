"""CLI entrypoint.

    uv run python main.py --email ./data/input_email.json

Resolves the PDF attachment relative to the email file, wires up the run
context, and kicks off the agent. All failure modes (missing files, unreadable
PDF, missing API key) surface as a single clean error line and a non-zero exit.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

from invoice_agent.agent import RunContext, build_agent, run_agent, set_context
from invoice_agent.email_loader import EmailReadError, find_attachment_name, load_email
from invoice_agent.pdf_utils import PdfReadError, extract_text_layer


def _resolve_pdf(email_path: Path, email: dict, override: str | None) -> Path:
    if override:
        return Path(override)
    name = find_attachment_name(email)
    if not name:
        raise FileNotFoundError("No attachment named in the email and no --pdf given.")
    candidate = email_path.parent / name
    if not candidate.exists():
        raise FileNotFoundError(
            f"Attachment '{name}' not found next to the email at {candidate}."
        )
    return candidate


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Invoice-intake agent")
    parser.add_argument("--email", required=True, help="Path to inbound email JSON")
    parser.add_argument("--pdf", help="Override path to the PDF attachment")
    parser.add_argument("--output", default="./output", help="Output directory")
    args = parser.parse_args(argv)

    load_dotenv()
    if not os.getenv("OPENAI_API_KEY"):
        print("ERROR: OPENAI_API_KEY not set. Add it to a .env file.", file=sys.stderr)
        return 2

    try:
        email_path = Path(args.email)
        email = load_email(email_path)
        pdf_path = _resolve_pdf(email_path, email, args.pdf)
        pdf_text = extract_text_layer(pdf_path)
    except (EmailReadError, PdfReadError, FileNotFoundError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    client = OpenAI()
    ctx = RunContext(
        client=client,
        pdf_path=str(pdf_path),
        pdf_text=pdf_text,
        email=email,
        output_dir=Path(args.output),
    )
    set_context(ctx)

    try:
        final = run_agent(build_agent())
    except Exception as exc:  # surface API/usage errors cleanly
        print(f"ERROR during agent run: {exc}", file=sys.stderr)
        return 1

    print(final)
    print(f"\nOutputs written to: {Path(args.output).resolve()}")
    return 0


def cli() -> None:
    raise SystemExit(main())


if __name__ == "__main__":
    cli()
