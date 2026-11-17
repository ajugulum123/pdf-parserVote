import pytest
from pydantic import ValidationError

from pdf_extract_ingest_gmail.config import (
    ENV_INTAKE_ADDRESS,
    AuthPolicy,
    IngestConfig,
)


def test_domain_buckets_are_lowercased_on_lookup() -> None:
    config = IngestConfig(domain_buckets={"Acme-Vendor.COM": "acme"})
    assert config.client_for_domain("acme-vendor.com") == "acme"
    assert config.client_for_domain("ACME-VENDOR.COM") == "acme"
    assert config.client_for_domain("@acme-vendor.com") == "acme"


def test_unknown_domain_returns_none() -> None:
    config = IngestConfig(domain_buckets={"acme-vendor.com": "acme"})
    assert config.client_for_domain("stranger.example") is None


def test_forwarder_allowlist_membership() -> None:
    config = IngestConfig(
        domain_buckets={}, forwarder_allowlist=frozenset({"Client-Internal.com", "mail.corp"})
    )
    assert config.is_forwarder("client-internal.com") is True
    assert config.is_forwarder("MAIL.CORP") is True
    assert config.is_forwarder("acme-vendor.com") is False


def test_forwarder_allowlist_accepts_single_string() -> None:
    # As loaded from a config file: a lone string is coerced to a one-member set.
    config = IngestConfig.from_mapping(
        {"domain_buckets": {}, "forwarder_allowlist": "client-internal.com"}
    )
    assert config.is_forwarder("client-internal.com") is True


def test_forwarder_allowlist_accepts_list() -> None:
    config = IngestConfig.from_mapping(
        {"domain_buckets": {}, "forwarder_allowlist": ["a.com", "b.com"]}
    )
    assert config.is_forwarder("a.com") is True
    assert config.is_forwarder("b.com") is True


def test_from_mapping_builds_full_config() -> None:
    config = IngestConfig.from_mapping(
        {
            "domain_buckets": {"acme-vendor.com": "acme"},
            "forwarder_allowlist": ["client-internal.com"],
            "auth_policy": {"require_dmarc_pass": False},
            "processed_label_id": "label-123",
            "quarantine_prefix": "q",
            "review_prefix": "r",
        }
    )
    assert config.client_for_domain("acme-vendor.com") == "acme"
    assert config.is_forwarder("client-internal.com") is True
    assert config.auth_policy.require_dmarc_pass is False
    assert config.processed_label_id == "label-123"
    assert config.quarantine_prefix == "q"


def test_from_env_reads_intake_address() -> None:
    config = IngestConfig.from_env(
        domain_buckets={"acme-vendor.com": "acme"},
        forwarder_allowlist=["client-internal.com"],
        env={ENV_INTAKE_ADDRESS: "invoices@intake.example"},
    )
    assert config.intake_address == "invoices@intake.example"
    assert config.client_for_domain("acme-vendor.com") == "acme"
    assert config.is_forwarder("client-internal.com") is True


def test_from_env_defaults_blank_intake_address() -> None:
    config = IngestConfig.from_env(domain_buckets={}, env={})
    assert config.intake_address == ""


def test_config_is_frozen() -> None:
    config = IngestConfig(domain_buckets={"acme-vendor.com": "acme"})
    with pytest.raises(ValidationError):
        config.processed_label_id = "nope"


def test_invalid_forwarder_allowlist_type_rejected() -> None:
    with pytest.raises(ValidationError):
        IngestConfig(domain_buckets={}, forwarder_allowlist=123)  # type: ignore[arg-type]


def test_default_auth_policy_is_strict_by_default() -> None:
    policy = AuthPolicy()
    assert policy.require_dmarc_pass is True
    assert policy.require_spf_or_dkim is True
