"""Tests for the CLI entrypoints (fake providers; reports to a temp output dir)."""

from pathlib import Path

import pytest

from pdf_extract_evals import cli


def test_run_main_writes_reports(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = cli.run_main(["--out", str(tmp_path)])
    assert code == 0
    assert (tmp_path / "run_report.md").is_file()
    assert (tmp_path / "audit_sample.md").is_file()
    assert "wrote" in capsys.readouterr().out


def test_run_main_loads_committed_dataset_by_default(tmp_path: Path) -> None:
    # Default --dataset points at the committed eval_set.json; it must exist and run.
    assert cli._DEFAULT_EVAL_SET.exists()
    assert cli.run_main(["--out", str(tmp_path), "--dataset", str(cli._DEFAULT_EVAL_SET)]) == 0


def test_calibrate_main_writes_report_and_recommendation(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = cli.calibrate_main(["--out", str(tmp_path)])
    assert code == 0
    assert (tmp_path / "calibration_report.md").is_file()
    assert "recommended messy threshold" in capsys.readouterr().out


def test_run_main_falls_back_to_fixtures_for_missing_dataset(tmp_path: Path) -> None:
    missing = tmp_path / "nope.json"
    assert cli.run_main(["--out", str(tmp_path), "--dataset", str(missing)]) == 0
    assert (tmp_path / "run_report.md").is_file()


def test_run_main_audit_sample_is_seed_stable(tmp_path: Path) -> None:
    out_a = tmp_path / "a"
    out_b = tmp_path / "b"
    assert cli.run_main(["--out", str(out_a), "--seed", "3"]) == 0
    assert cli.run_main(["--out", str(out_b), "--seed", "3"]) == 0
    sample_a = (out_a / "audit_sample.md").read_text(encoding="utf-8")
    sample_b = (out_b / "audit_sample.md").read_text(encoding="utf-8")
    # Same seed → same drawn rows (ignoring the generated-at timestamp line).
    rows_a = [ln for ln in sample_a.splitlines() if ln.startswith("|")]
    rows_b = [ln for ln in sample_b.splitlines() if ln.startswith("|")]
    assert rows_a == rows_b
