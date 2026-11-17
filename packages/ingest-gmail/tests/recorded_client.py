"""A recorded-fixture :class:`GmailClient` for tests — no live mailbox, no network.

Loads the JSON fixtures under ``fixtures/gmail/`` (recorded-shaped Gmail API responses)
and serves raw message bytes from them. ``modify_labels`` and ``watch`` are recorded in
memory so tests can assert the message was labelled processed.
"""

import base64
import json
from pathlib import Path
from typing import Any

from pdf_extract_ingest_gmail.gmail_client import GmailWatch

FIXTURES = Path(__file__).parent / "fixtures" / "gmail"


class RecordedGmailClient:
    """Serves raw messages from JSON fixtures and records label/watch calls."""

    def __init__(self, fixtures: Path = FIXTURES) -> None:
        self._fixtures = fixtures
        self.labeled: list[tuple[str, tuple[str, ...], tuple[str, ...]]] = []
        self.watched: list[tuple[str, tuple[str, ...]]] = []

    def _load(self, name: str) -> dict[str, Any]:
        data: dict[str, Any] = json.loads((self._fixtures / f"{name}.json").read_text())
        return data

    async def watch(self, topic: str, label_ids: tuple[str, ...] = ()) -> GmailWatch:
        self.watched.append((topic, label_ids))
        return GmailWatch(history_id="900100")

    async def history_list(self, start_history_id: str) -> tuple[str, ...]:
        history: list[dict[str, Any]] = self._load("history")["history"]
        ids: list[str] = []
        for record in history:
            for added in record.get("messagesAdded", []):
                ids.append(str(added["message"]["id"]))
        return tuple(ids)

    async def get_message_raw(self, message_id: str) -> bytes:
        name = _FIXTURE_BY_GMAIL_ID[message_id]
        raw_b64: str = self._load(name)["raw"]
        return base64.urlsafe_b64decode(raw_b64.encode("ascii"))

    async def modify_labels(
        self, message_id: str, *, add: tuple[str, ...] = (), remove: tuple[str, ...] = ()
    ) -> None:
        self.labeled.append((message_id, add, remove))


# Gmail API message id → fixture file stem.
_FIXTURE_BY_GMAIL_ID = {
    "gm-accept": "accept",
    "gm-authfail": "authfail",
    "gm-forwarded": "forwarded",
    "gm-unknown": "unknown",
    "gm-zip": "zipattach",
    "gm-encrypted": "encrypted",
    "gm-dupecontent": "dupecontent",
}
