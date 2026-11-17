"""The Gmail client interface and its Google-SDK implementation.

The pipeline talks to Gmail only through the small async :class:`GmailClient` Protocol, so
tests drive intake with a recorded-fixture double and never touch the network. The
concrete :class:`GoogleGmailClient` wraps the official ``google-api-python-client`` +
``google-auth`` using a service account with **domain-wide delegation** (it impersonates
the dedicated intake mailbox), scoped to read-only plus label modification only. The
Google SDK is imported lazily so importing this module — or running the core/tests —
never requires the SDK or any credentials.
"""

import asyncio
import base64
from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

# Least privilege: read messages and modify labels (to mark processed). Nothing else.
GMAIL_SCOPES: tuple[str, ...] = (
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.modify",
)


class GmailWatch(BaseModel):
    """The result of starting a Gmail push watch."""

    model_config = ConfigDict(frozen=True)

    history_id: str
    expiration: int | None = None


@runtime_checkable
class GmailClient(Protocol):
    """The minimal Gmail operations intake needs. All async: every call is network I/O."""

    async def watch(self, topic: str, label_ids: tuple[str, ...] = ()) -> GmailWatch:
        """Start push notifications to ``topic``; return the current history id."""
        ...

    async def history_list(self, start_history_id: str) -> tuple[str, ...]:
        """Return the message ids added since ``start_history_id``."""
        ...

    async def get_message_raw(self, message_id: str) -> bytes:
        """Return the full RFC822 bytes of ``message_id`` (Gmail ``format=raw``)."""
        ...

    async def modify_labels(
        self, message_id: str, *, add: tuple[str, ...] = (), remove: tuple[str, ...] = ()
    ) -> None:
        """Add and/or remove labels on ``message_id``."""
        ...


def _decode_raw(raw_b64url: str) -> bytes:
    return base64.urlsafe_b64decode(raw_b64url.encode("ascii"))


def _added_message_ids(history: list[dict[str, Any]]) -> tuple[str, ...]:
    ids: list[str] = []
    seen: set[str] = set()
    for record in history:
        for added in record.get("messagesAdded", []):
            message = added.get("message", {})
            mid = message.get("id")
            if mid and mid not in seen:
                seen.add(mid)
                ids.append(mid)
    return tuple(ids)


class GoogleGmailClient:
    """A :class:`GmailClient` backed by the Google API SDK and a delegated service account.

    Build it from a service-account key file (``service_account_file``, typically the path
    in ``PDF_EXTRACT_GMAIL_DELEGATION_SA``) or from pre-built ``credentials`` (e.g. from
    Workload Identity Federation, so no key file touches disk). ``delegated_user`` is the
    intake mailbox to impersonate (``PDF_EXTRACT_GMAIL_INTAKE_ADDRESS``).
    """

    def __init__(
        self,
        delegated_user: str,
        *,
        service_account_file: str | None = None,
        credentials: Any | None = None,
        user_id: str = "me",
    ) -> None:
        if not delegated_user:
            raise ValueError("delegated_user (the intake mailbox) is required")
        if credentials is None and service_account_file is None:
            raise ValueError("provide either service_account_file or credentials")
        self._delegated_user = delegated_user
        self._service_account_file = service_account_file
        self._credentials = credentials
        self._user_id = user_id
        self._service: Any | None = None

    def _build_service(self) -> Any:
        # Lazy imports: the Google SDK is only needed by this concrete client. Accessed
        # through `Any` locals so partially-typed SDK calls don't fail strict checking.
        from google.oauth2 import service_account
        from googleapiclient.discovery import build

        sa: Any = service_account
        make: Any = build
        credentials: Any = self._credentials
        if credentials is None:
            credentials = sa.Credentials.from_service_account_file(
                self._service_account_file, scopes=list(GMAIL_SCOPES)
            )
        if hasattr(credentials, "with_subject"):
            credentials = credentials.with_subject(self._delegated_user)
        return make("gmail", "v1", credentials=credentials, cache_discovery=False)

    def _service_handle(self) -> Any:
        if self._service is None:
            self._service = self._build_service()
        return self._service

    async def watch(self, topic: str, label_ids: tuple[str, ...] = ()) -> GmailWatch:
        body: dict[str, Any] = {"topicName": topic}
        if label_ids:
            body["labelIds"] = list(label_ids)

        def _call() -> dict[str, Any]:
            service = self._service_handle()
            request = service.users().watch(userId=self._user_id, body=body)
            result: dict[str, Any] = request.execute()
            return result

        result = await asyncio.to_thread(_call)
        return GmailWatch(history_id=str(result["historyId"]), expiration=result.get("expiration"))

    async def history_list(self, start_history_id: str) -> tuple[str, ...]:
        def _call() -> tuple[str, ...]:
            service = self._service_handle()
            history: list[dict[str, Any]] = []
            request = (
                service.users()
                .history()
                .list(
                    userId=self._user_id,
                    startHistoryId=start_history_id,
                    historyTypes=["messageAdded"],
                )
            )
            while request is not None:
                response = request.execute()
                history.extend(response.get("history", []))
                request = service.users().history().list_next(request, response)
            return _added_message_ids(history)

        return await asyncio.to_thread(_call)

    async def get_message_raw(self, message_id: str) -> bytes:
        def _call() -> bytes:
            service = self._service_handle()
            message = (
                service.users()
                .messages()
                .get(userId=self._user_id, id=message_id, format="raw")
                .execute()
            )
            return _decode_raw(message["raw"])

        return await asyncio.to_thread(_call)

    async def modify_labels(
        self, message_id: str, *, add: tuple[str, ...] = (), remove: tuple[str, ...] = ()
    ) -> None:
        body = {"addLabelIds": list(add), "removeLabelIds": list(remove)}

        def _call() -> None:
            service = self._service_handle()
            service.users().messages().modify(
                userId=self._user_id, id=message_id, body=body
            ).execute()

        await asyncio.to_thread(_call)


class GmailHistoryNotification(BaseModel):
    """The decoded Gmail push payload delivered via Pub/Sub (email + new history id)."""

    model_config = ConfigDict(frozen=True, coerce_numbers_to_str=True)

    email_address: str = Field(alias="emailAddress")
    history_id: str = Field(alias="historyId")

    @classmethod
    def from_pubsub_data(cls, data_b64: str) -> "GmailHistoryNotification":
        """Decode the base64 ``message.data`` field of a Pub/Sub push into a notification."""
        import json

        decoded = base64.b64decode(data_b64.encode("ascii"))
        payload = json.loads(decoded)
        return cls.model_validate(payload)
