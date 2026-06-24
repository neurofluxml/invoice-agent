"""Inbound email loading.

The sample is a Microsoft Graph-style JSON envelope. We pull out the fields the
extractor actually benefits from (subject, body, attachment names) and flatten
them to a short text block — we deliberately do NOT dump the whole JSON into the
prompt.
"""

from __future__ import annotations

import json
from pathlib import Path


class EmailReadError(RuntimeError):
    pass


def load_email(email_path: str | Path) -> dict:
    path = Path(email_path)
    if not path.exists():
        raise EmailReadError(f"Email file not found: {path}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise EmailReadError(f"Email file is not valid JSON: {exc}") from exc


def _get(d: dict, *keys, default=None):
    """Case-insensitive nested getter (Graph uses PascalCase, others camelCase)."""
    cur = d
    for key in keys:
        if not isinstance(cur, dict):
            return default
        match = next((cur[k] for k in cur if k.lower() == key.lower()), None)
        if match is None:
            return default
        cur = match
    return cur


def email_summary(email: dict) -> dict:
    """Return a small normalised dict of the useful email fields."""
    msg = _get(email, "Message", default=email)
    subject = _get(msg, "Subject", default="")
    body = _get(msg, "Body", "Content", default="")
    sender = _get(msg, "From", "EmailAddress", "Address", default="")
    attachments = [
        _get(a, "Name", default="")
        for a in (_get(msg, "Attachments", default=[]) or [])
    ]
    return {
        "subject": subject,
        "from": sender,
        "body": body,
        "attachments": [a for a in attachments if a],
    }


def email_context_text(email: dict) -> str:
    """Flatten the email to a compact text block for the extraction prompt."""
    s = email_summary(email)
    parts = [
        f"Subject: {s['subject']}",
        f"From: {s['from']}",
        f"Attachments: {', '.join(s['attachments']) or 'none'}",
        "Body:",
        s["body"],
    ]
    return "\n".join(parts)


def find_attachment_name(email: dict) -> str | None:
    s = email_summary(email)
    return s["attachments"][0] if s["attachments"] else None
