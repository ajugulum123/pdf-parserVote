"""Render run, calibration and audit-sample results as readable Markdown reports.

Reports are written to an output directory (never committed). Each writer returns the path
it wrote, and :func:`render_*` builds the text so the formatting is unit-testable without
touching the filesystem.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from pdf_extract_evals.audit_sample import AuditSample
from pdf_extract_evals.calibration import CalibrationReport
from pdf_extract_evals.metrics import Rate, RunReport


def _pct(rate: Rate) -> str:
    return f"{rate.count}/{rate.total} ({rate.value * 100:.1f}%)"


def _cost(value: Decimal | None) -> str:
    return "n/a" if value is None else f"${value:.5f}"


def _timestamp() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")


def _write(text: str, out_dir: str | Path, name: str) -> Path:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    path = out / name
    path.write_text(text, encoding="utf-8")
    return path


def render_run_report(report: RunReport) -> str:
    s = report.summary()
    lines: list[str] = [
        "# Extraction eval report",
        "",
        f"_Generated {_timestamp()} · {s.document_count} documents · {s.field_count} fields_",
        "",
        "## Headline",
        "",
        "| Metric | Value |",
        "| --- | --- |",
        f"| Field accuracy (pipeline) | {_pct(s.overall_accuracy)} |",
        f"| Field accuracy (single-model baseline) | {_pct(s.baseline_accuracy)} |",
        f"| Escalation rate (judge or human) | {_pct(s.escalation_rate)} |",
        f"| Human-review rate | {_pct(s.human_review_rate)} |",
        f"| Mean cost per document | {_cost(s.mean_cost_per_doc)} |",
        f"| Total cost ({s.priced_doc_count} priced docs) | {_cost(s.total_cost)} |",
        "",
        "## Accuracy by document type",
        "",
        "| Doc type | Accuracy |",
        "| --- | --- |",
    ]
    lines += [f"| {dt} | {_pct(r)} |" for dt, r in sorted(s.accuracy_by_doc_type.items())]
    lines += ["", "## Accuracy by field", "", "| Field | Accuracy |", "| --- | --- |"]
    lines += [f"| {name} | {_pct(r)} |" for name, r in sorted(s.accuracy_by_field.items())]
    lines += [
        "",
        "## Per-document detail",
        "",
        "| Document | Type | Fields correct | Cost |",
        "| --- | --- | --- | --- |",
    ]
    for doc in report.documents:
        correct = sum(1 for f in doc.fields if f.correct)
        lines.append(
            f"| {doc.doc_id} | {doc.doc_type} | {correct}/{len(doc.fields)} | {_cost(doc.cost)} |"
        )
    lines.append("")
    return "\n".join(lines)


def render_calibration_report(report: CalibrationReport) -> str:
    lines: list[str] = [
        "# Triage calibration report",
        "",
        f"_Generated {_timestamp()} · {report.clean_count} clean / "
        f"{report.messy_count} messy pages_",
        "",
        f"**Recommended messy threshold: {report.recommended_threshold:.2f}** "
        "(fewest false-cleans, tie-broken toward fewer false-messies).",
        "",
        "false-clean = labeled messy but called clean (dangerous: silent bad data). "
        "false-messy = labeled clean but called messy (only an extra OCR pass).",
        "",
        "## Error rates by threshold",
        "",
        "| Threshold | false-clean | false-messy |",
        "| --- | --- | --- |",
    ]
    for r in report.results:
        mark = " ⟵ recommended" if r.threshold == report.recommended_threshold else ""
        lines.append(f"| {r.threshold:.2f}{mark} | {_pct(r.false_clean)} | {_pct(r.false_messy)} |")
    lines += ["", "## Page scores", "", "| Page | Label | Score |", "| --- | --- | --- |"]
    lines += [f"| {p.page_id} | {p.label.value} | {p.score:.3f} |" for p in report.page_scores]
    lines.append("")
    return "\n".join(lines)


def render_audit_sample(sample: AuditSample) -> str:
    lines: list[str] = [
        "# Audit sample",
        "",
        f"_Generated {_timestamp()} · seed {sample.seed}_",
        "",
        f"Drawn from {sample.total_gate_pass_pages} gate-passed pages and "
        f"{sample.total_judge_fields} judge-resolved fields.",
        "",
        "## Pages that passed every gate (hand-check for false cleans)",
        "",
        "| Document | Page |",
        "| --- | --- |",
    ]
    lines += [f"| {p.document_id} | {p.page_number} |" for p in sample.pages]
    if not sample.pages:
        lines.append("| _(none)_ | |")
    lines += [
        "",
        "## Fields the judge resolved (hand-check the pick against the page)",
        "",
        "| Document | Field | Judge value |",
        "| --- | --- | --- |",
    ]
    lines += [
        f"| {f.document_id} | {f.field_name} | "
        f"{f.chosen_value if f.chosen_value is not None else '_none_'} |"
        for f in sample.judge_fields
    ]
    if not sample.judge_fields:
        lines.append("| _(none)_ | | |")
    lines.append("")
    return "\n".join(lines)


def write_run_report(report: RunReport, out_dir: str | Path) -> Path:
    return _write(render_run_report(report), out_dir, "run_report.md")


def write_calibration_report(report: CalibrationReport, out_dir: str | Path) -> Path:
    return _write(render_calibration_report(report), out_dir, "calibration_report.md")


def write_audit_sample(sample: AuditSample, out_dir: str | Path) -> Path:
    return _write(render_audit_sample(sample), out_dir, "audit_sample.md")
