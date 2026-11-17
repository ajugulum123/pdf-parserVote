"""Tests for triage threshold calibration over the labeled page set."""

from pdf_extract_evals import fixtures
from pdf_extract_evals.calibration import calibrate, page_score
from pdf_extract_evals.dataset import LabeledPage, LabeledPageSet, PageLabel


def test_page_score_separates_clean_from_messy_inline_text() -> None:
    clean = LabeledPage(page_id="c", label=PageLabel.CLEAN, text_layer=fixtures.CLEAN_SAMPLE_TEXT)
    messy = LabeledPage(page_id="m", label=PageLabel.MESSY, text_layer=fixtures.MESSY_SAMPLE_TEXT)
    assert page_score(clean) < page_score(messy)


def test_page_score_reads_fixture_pdf_pages() -> None:
    digital = LabeledPage(page_id="d", label=PageLabel.CLEAN, pdf_fixture="digital.pdf")
    scanned = LabeledPage(page_id="s", label=PageLabel.MESSY, pdf_fixture="scanned.pdf")
    root = fixtures.TRIAGE_FIXTURES_DIR
    assert page_score(digital, fixtures_root=root) < page_score(scanned, fixtures_root=root)


def test_calibration_recommends_a_cleanly_separating_threshold() -> None:
    report = calibrate(fixtures.build_labeled_pages(), fixtures_root=fixtures.TRIAGE_FIXTURES_DIR)
    assert report.clean_count == 4
    assert report.messy_count == 5
    # The fixture scores separate, so the recommended threshold makes zero errors of both kinds.
    best = next(r for r in report.results if r.threshold == report.recommended_threshold)
    assert best.false_clean.count == 0
    assert best.false_messy.count == 0


def test_error_rates_move_monotonically_with_the_threshold() -> None:
    # A very low threshold calls everything messy (max false-messy); a very high one calls
    # everything clean (max false-clean).
    pages = LabeledPageSet(
        pages=(
            LabeledPage(page_id="c", label=PageLabel.CLEAN, text_layer=fixtures.CLEAN_SAMPLE_TEXT),
            LabeledPage(page_id="m", label=PageLabel.MESSY, text_layer=fixtures.MESSY_SAMPLE_TEXT),
        )
    )
    report = calibrate(pages, thresholds=(0.05, 0.95))
    low, high = report.results
    assert low.false_messy.count == 1 and low.false_clean.count == 0
    assert high.false_clean.count == 1 and high.false_messy.count == 0


def test_default_thresholds_span_the_unit_interval() -> None:
    from pdf_extract_evals.calibration import DEFAULT_THRESHOLDS

    assert DEFAULT_THRESHOLDS[0] == 0.05
    assert DEFAULT_THRESHOLDS[-1] == 0.95
    assert len(DEFAULT_THRESHOLDS) == 19


def test_page_score_requires_fixtures_root_for_pdf_pages() -> None:
    import pytest

    page = LabeledPage(page_id="d", label=PageLabel.CLEAN, pdf_fixture="digital.pdf")
    with pytest.raises(ValueError):
        page_score(page)


def test_recommendation_breaks_ties_toward_fewer_false_messies() -> None:
    # Two clean and two messy pages that separate cleanly: several thresholds give zero
    # false-cleans, and the tie-break prefers the one with the fewest false-messies.
    pages = LabeledPageSet(
        pages=(
            LabeledPage(page_id="c1", label=PageLabel.CLEAN, text_layer=fixtures.CLEAN_SAMPLE_TEXT),
            LabeledPage(page_id="c2", label=PageLabel.CLEAN, text_layer=fixtures.CLEAN_SAMPLE_TEXT),
            LabeledPage(page_id="m1", label=PageLabel.MESSY, text_layer=fixtures.MESSY_SAMPLE_TEXT),
            LabeledPage(page_id="m2", label=PageLabel.MESSY, text_layer=fixtures.MESSY_SAMPLE_TEXT),
        )
    )
    report = calibrate(pages)
    best = next(r for r in report.results if r.threshold == report.recommended_threshold)
    assert best.false_clean.count == 0
    assert best.false_messy.count == 0
