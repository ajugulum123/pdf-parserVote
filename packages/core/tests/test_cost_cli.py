"""The `cost-estimate` CLI: estimate mode and reconcile-against-audit mode."""

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from pdf_extract_core.cost.cli import main
from pdf_extract_core.models.audit import (
    AuditRecord,
    CallKind,
    CallUsage,
    GateDecision,
    VersionInfo,
)

_NOW = datetime(2026, 11, 16, tzinfo=UTC)


def test_estimate_mode_prints_cost_and_passes_sanity(capsys) -> None:  # type: ignore[no-untyped-def]
    code = main(["--pages", "3", "--escalations", "1"])
    out = capsys.readouterr().out
    assert code == 0
    assert "estimate: $" in out
    assert "sanity: ok" in out


def test_unknown_model_is_a_usage_error(capsys) -> None:  # type: ignore[no-untyped-def]
    code = main(["--pages", "1", "--llm-a", "no-such-model"])
    err = capsys.readouterr().err
    assert code == 2
    assert "no-such-model" in err


def _write_audit(path: Path) -> None:
    audit = AuditRecord(
        document_id="sha256:x",
        client_id="c",
        versions=VersionInfo(python="3.11.0"),
        gate_decisions=(
            GateDecision(gate="triage", outcome="clean", reason="", page_number=1, timestamp=_NOW),
        ),
        usages=(
            CallUsage(
                call_id="a",
                kind=CallKind.LLM_EXTRACT,
                source="llm_a",
                model_name="claude-sonnet-5-5",
                input_tokens=1500,
                output_tokens=120,
                timestamp=_NOW,
                cost=Decimal("0.0042"),
            ),
        ),
        started_at=_NOW,
        finished_at=_NOW,
    )
    path.write_text(audit.model_dump_json(), encoding="utf-8")


def test_reconcile_mode_reports_estimate_recorded_and_ratio(tmp_path: Path, capsys) -> None:  # type: ignore[no-untyped-def]
    audit_path = tmp_path / "audit.json"
    _write_audit(audit_path)
    code = main(
        [
            "--audit",
            str(audit_path),
            "--tokens-per-page",
            "1500",
            "--voter-output-tokens",
            "120",
        ]
    )
    out = capsys.readouterr().out
    assert code == 0
    assert "pages=1 escalations=0" in out
    assert "recorded: $0.004200" in out
    assert "ratio" in out


def test_reconcile_mode_missing_file(capsys) -> None:  # type: ignore[no-untyped-def]
    code = main(["--audit", "/no/such/audit.json"])
    assert code == 2
    assert "no such audit file" in capsys.readouterr().err
