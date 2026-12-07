"""Email providers. Postmark over HTTP (mocked with respx in tests) or a local outbox."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Protocol

import httpx
from mb_core.config import Settings

from mb_workers.notifications.templates import Rendered


class EmailProvider(Protocol):
    def send(self, to: str, msg: Rendered, tag: str) -> str: ...


class PostmarkProvider:
    URL = "https://api.postmarkapp.com/email"

    def __init__(self, settings: Settings) -> None:
        self.s = settings

    def send(self, to: str, msg: Rendered, tag: str) -> str:
        stream = (
            self.s.postmark_message_stream_mkt if msg.stream == "mkt" else self.s.postmark_message_stream_tx
        )
        r = httpx.post(
            self.URL,
            headers={"X-Postmark-Server-Token": self.s.postmark_server_token, "Accept": "application/json"},
            json={
                "From": self.s.email_from,
                "To": to,
                "Subject": msg.subject,
                "TextBody": msg.text,
                "MessageStream": stream,
                "Tag": tag,
            },
            timeout=10,
        )
        r.raise_for_status()
        return str(r.json().get("MessageID", ""))


class OutboxProvider:
    """Dev/test: writes messages to .data/outbox/*.json (stands in for mailpit)."""

    def __init__(self, root: str = ".data/outbox") -> None:
        self.root = Path(root)

    def send(self, to: str, msg: Rendered, tag: str) -> str:
        self.root.mkdir(parents=True, exist_ok=True)
        n = len(list(self.root.glob("*.json"))) + 1
        ref = f"outbox-{n:06d}"
        (self.root / f"{ref}.json").write_text(
            json.dumps({"to": to, "subject": msg.subject, "text": msg.text, "tag": tag})
        )
        return ref


def get_email_provider(settings: Settings) -> EmailProvider:
    return PostmarkProvider(settings) if settings.email_provider == "postmark" else OutboxProvider()
