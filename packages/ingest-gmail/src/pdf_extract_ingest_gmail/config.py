"""Client-specific intake configuration — never hardcoded in the logic.

Domain buckets (which sender domain belongs to which client) and the forwarder
allow-list are client data and come from a loaded config (a mapping / JSON file). The
intake mailbox address and the processed-label id come from the environment by the fixed
names (see the repo-root ``.env.example``). The auth policy is tunable per deployment.
"""

import os
from collections.abc import Mapping

from pydantic import BaseModel, ConfigDict, Field, field_validator

from pdf_extract_ingest_gmail.models import AuthResults, AuthStatus

# This package owns these environment-variable names (fixed by the repo-root
# ``.env.example``); it reads only names/addresses here, never secrets.
ENV_INTAKE_ADDRESS = "PDF_EXTRACT_GMAIL_INTAKE_ADDRESS"
ENV_PUBSUB_TOPIC = "PDF_EXTRACT_GMAIL_PUBSUB_TOPIC"
ENV_PUBSUB_SUBSCRIPTION = "PDF_EXTRACT_GMAIL_PUBSUB_SUBSCRIPTION"
ENV_DELEGATION_SA = "PDF_EXTRACT_GMAIL_DELEGATION_SA"


def _norm_domain(domain: str) -> str:
    return domain.strip().lower().lstrip("@")


class AuthPolicy(BaseModel):
    """Which authentication results an accepted message must satisfy.

    The default is DMARC must pass and at least one of SPF or DKIM must pass — a spoofed
    sender rarely clears all three. Everything is tunable per deployment.
    """

    model_config = ConfigDict(frozen=True)

    require_dmarc_pass: bool = True
    require_spf_or_dkim: bool = True
    require_spf_pass: bool = False
    require_dkim_pass: bool = False

    def evaluate(self, auth: AuthResults) -> tuple[bool, str]:
        """Return ``(passed, reason)`` for ``auth`` under this policy."""
        reasons: list[str] = []
        if self.require_dmarc_pass and auth.dmarc is not AuthStatus.PASS:
            reasons.append(f"dmarc={auth.dmarc.value}")
        if self.require_spf_pass and auth.spf is not AuthStatus.PASS:
            reasons.append(f"spf={auth.spf.value}")
        if self.require_dkim_pass and auth.dkim is not AuthStatus.PASS:
            reasons.append(f"dkim={auth.dkim.value}")
        if self.require_spf_or_dkim and not (
            auth.spf is AuthStatus.PASS or auth.dkim is AuthStatus.PASS
        ):
            reasons.append(
                f"neither spf nor dkim passed (spf={auth.spf.value}, dkim={auth.dkim.value})"
            )
        if reasons:
            return False, "; ".join(reasons)
        return True, "auth ok"


class IngestConfig(BaseModel):
    """All client-specific and deployment intake settings."""

    model_config = ConfigDict(frozen=True)

    domain_buckets: dict[str, str] = Field(default_factory=dict)
    forwarder_allowlist: frozenset[str] = frozenset()
    auth_policy: AuthPolicy = AuthPolicy()
    intake_address: str = ""
    processed_label_id: str = "pdf-extract-processed"
    quarantine_prefix: str = "quarantine"
    review_prefix: str = "review"

    @field_validator("domain_buckets", mode="before")
    @classmethod
    def _lower_buckets(cls, value: Mapping[str, str]) -> dict[str, str]:
        return {_norm_domain(k): v for k, v in dict(value).items()}

    @field_validator("forwarder_allowlist", mode="before")
    @classmethod
    def _lower_allowlist(cls, value: object) -> frozenset[str]:
        if isinstance(value, str):
            value = [value]
        if not isinstance(value, (list, tuple, set, frozenset)):
            raise ValueError("forwarder_allowlist must be a string or an iterable of strings")
        return frozenset(_norm_domain(str(item)) for item in value)

    def client_for_domain(self, domain: str) -> str | None:
        """Return the client id configured for ``domain``, or ``None`` if unknown."""
        return self.domain_buckets.get(_norm_domain(domain))

    def is_forwarder(self, domain: str) -> bool:
        """Return whether ``domain`` is an allow-listed internal forwarder."""
        return _norm_domain(domain) in self.forwarder_allowlist

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> "IngestConfig":
        """Build from a loaded config mapping (e.g. parsed JSON/YAML)."""
        return cls.model_validate(data)

    @classmethod
    def from_env(
        cls,
        *,
        domain_buckets: Mapping[str, str],
        forwarder_allowlist: object = (),
        auth_policy: AuthPolicy | None = None,
        processed_label_id: str = "pdf-extract-processed",
        env: Mapping[str, str] | None = None,
    ) -> "IngestConfig":
        """Build with client buckets passed in and the intake address read from the env."""
        environ = env if env is not None else os.environ
        return cls(
            domain_buckets=dict(domain_buckets),
            forwarder_allowlist=forwarder_allowlist,  # type: ignore[arg-type]
            auth_policy=auth_policy or AuthPolicy(),
            intake_address=environ.get(ENV_INTAKE_ADDRESS, ""),
            processed_label_id=processed_label_id,
        )
