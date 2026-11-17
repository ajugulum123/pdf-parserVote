import asyncio
import base64
import json

import pytest
from recorded_client import RecordedGmailClient

from pdf_extract_ingest_gmail.gmail_client import (
    GMAIL_SCOPES,
    GmailClient,
    GmailHistoryNotification,
    GmailWatch,
    GoogleGmailClient,
    _added_message_ids,
    _decode_raw,
)


def test_recorded_client_satisfies_protocol() -> None:
    assert isinstance(RecordedGmailClient(), GmailClient)


def test_recorded_client_history_and_raw_roundtrip() -> None:
    client = RecordedGmailClient()
    ids = asyncio.run(client.history_list("0"))
    assert ids == ("gm-accept", "gm-zip")
    raw = asyncio.run(client.get_message_raw("gm-accept"))
    assert raw.startswith(b"From:")
    assert b"Invoice 1001" in raw


def test_scopes_are_least_privilege() -> None:
    assert GMAIL_SCOPES == (
        "https://www.googleapis.com/auth/gmail.readonly",
        "https://www.googleapis.com/auth/gmail.modify",
    )


def test_decode_raw_is_urlsafe_base64() -> None:
    encoded = base64.urlsafe_b64encode(b"hello?>_ world").decode()
    assert _decode_raw(encoded) == b"hello?>_ world"


def test_added_message_ids_dedupes_in_order() -> None:
    history = [
        {"messagesAdded": [{"message": {"id": "a"}}, {"message": {"id": "b"}}]},
        {"messagesAdded": [{"message": {"id": "a"}}, {"message": {"id": "c"}}]},
        {"labelsAdded": [{"message": {"id": "ignored"}}]},
    ]
    assert _added_message_ids(history) == ("a", "b", "c")


def test_history_notification_decodes_pubsub_payload() -> None:
    data = base64.b64encode(
        json.dumps({"emailAddress": "invoices@intake.example", "historyId": 4242}).encode()
    ).decode()
    note = GmailHistoryNotification.from_pubsub_data(data)
    assert note.email_address == "invoices@intake.example"
    assert note.history_id == "4242"


def test_watch_model_defaults() -> None:
    watch = GmailWatch(history_id="100")
    assert watch.history_id == "100"
    assert watch.expiration is None


def test_google_client_requires_delegated_user() -> None:
    with pytest.raises(ValueError, match="delegated_user"):
        GoogleGmailClient("", service_account_file="/tmp/sa.json")


def test_google_client_requires_credentials_source() -> None:
    with pytest.raises(ValueError, match="service_account_file or credentials"):
        GoogleGmailClient("invoices@intake.example")


def test_google_client_builds_service_with_delegation(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, object] = {}

    class _Creds:
        def with_subject(self, subject: str) -> "_Creds":
            captured["subject"] = subject
            return self

    def _fake_build(name: str, version: str, **kwargs: object) -> str:
        captured["name"] = name
        captured["version"] = version
        captured["credentials"] = kwargs.get("credentials")
        return "service-handle"

    import googleapiclient.discovery as discovery

    monkeypatch.setattr(discovery, "build", _fake_build)
    client = GoogleGmailClient("invoices@intake.example", credentials=_Creds())
    service = client._build_service()
    assert service == "service-handle"
    assert captured["name"] == "gmail"
    assert captured["subject"] == "invoices@intake.example"
    assert isinstance(captured["credentials"], _Creds)
