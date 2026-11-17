"""The committed small fixture set: synthetic invoices/receipts and labeled pages.

These are the *fixtures* the Phase-6 scripts run against end to end — a stand-in for the
real 50-100 document eval set and few-hundred-page calibration set, small enough to run in
the test suite with no keys. Every document carries its ground truth and the hand-written
voter responses that drive the fakes; between them the documents exercise each decision
path (unanimous accept, logged miss, parser-outvoted → judge, judge → human, abstain →
single-grounded) across two document types. The labeled page set reuses the committed
Phase-2 triage fixture PDFs plus a few inline pages so the threshold sweep is meaningful.

:func:`write_fixtures` serializes both to the JSON formats in :mod:`pdf_extract_evals.dataset`.
"""

from __future__ import annotations

from pathlib import Path

from pdf_extract_core.models.schema import FieldSchema, FieldSpec, FieldType, Normalization
from pdf_extract_evals.dataset import (
    EvalSet,
    GroundTruthDoc,
    LabeledPage,
    LabeledPageSet,
    PageLabel,
    PageSpec,
    VoterResponses,
    dump_json,
)

# Repo root, resolved from this file (evals/src/pdf_extract_evals/fixtures.py → parents[3]).
_REPO_ROOT = Path(__file__).resolve().parents[3]
TRIAGE_FIXTURES_DIR = _REPO_ROOT / "packages" / "core" / "tests" / "fixtures" / "triage"


def _f(name: str, type_: FieldType, norm: Normalization, *, critical: bool) -> FieldSpec:
    return FieldSpec(name=name, type=type_, description=name, normalization=norm, critical=critical)


def invoice_schema() -> FieldSchema:
    return FieldSchema(
        doc_type="invoice",
        fields=(
            _f("invoice_number", FieldType.STRING, Normalization.TRIM_CASEFOLD, critical=True),
            _f("total", FieldType.CURRENCY, Normalization.CURRENCY, critical=True),
            _f("date", FieldType.DATE, Normalization.ISO_DATE, critical=True),
            _f("notes", FieldType.STRING, Normalization.TRIM_CASEFOLD, critical=False),
        ),
    )


def receipt_schema() -> FieldSchema:
    return FieldSchema(
        doc_type="receipt",
        fields=(
            _f("merchant", FieldType.STRING, Normalization.TRIM_CASEFOLD, critical=False),
            _f("total", FieldType.CURRENCY, Normalization.CURRENCY, critical=True),
            _f("date", FieldType.DATE, Normalization.ISO_DATE, critical=True),
        ),
    )


def _page(text: str) -> tuple[PageSpec, ...]:
    return (PageSpec(page_number=1, text_layer=text),)


def _invoice_docs() -> list[GroundTruthDoc]:
    return [
        # 1) Unanimous accept on a clean page → an all-accepted doc (a gate-pass page).
        GroundTruthDoc(
            doc_id="inv-001",
            doc_type="invoice",
            client_id="client-acme",
            pages=_page(
                "Invoice INV-1001 issued 2026-03-01 for consulting services rendered. "
                "Total: $100.00 due on receipt. Notes: paid in full. Thank you for your business."
            ),
            ground_truth={
                "invoice_number": "INV-1001",
                "total": "$100.00",
                "date": "2026-03-01",
                "notes": "paid in full",
            },
            voters=VoterResponses(
                llm_a={
                    "invoice_number": "INV-1001",
                    "total": "$100.00",
                    "date": "2026-03-01",
                    "notes": "paid in full",
                },
                llm_b={
                    "invoice_number": "INV-1001",
                    "total": "$100.00",
                    "date": "2026-03-01",
                    "notes": "paid in full",
                },
            ),
        ),
        # 2) LLM B misses the invoice number → "accept X, log B's miss"; still all accepted.
        GroundTruthDoc(
            doc_id="inv-002",
            doc_type="invoice",
            client_id="client-acme",
            pages=_page(
                "Invoice INV-2002 dated 2026-03-05 for monthly services. "
                "Total: $250.00 payable net 30. Notes: net 30 terms apply."
            ),
            ground_truth={
                "invoice_number": "INV-2002",
                "total": "$250.00",
                "date": "2026-03-05",
                "notes": "net 30 terms apply",
            },
            voters=VoterResponses(
                llm_a={
                    "invoice_number": "INV-2002",
                    "total": "$250.00",
                    "date": "2026-03-05",
                    "notes": "net 30 terms apply",
                },
                llm_b={
                    "invoice_number": "INV-2OO2",  # OCR-style confusion of 0/O
                    "total": "$250.00",
                    "date": "2026-03-05",
                    "notes": "net 30 terms apply",
                },
            ),
        ),
        # 3) Parser outvoted on total → judge accepts; LLMs disagree on date → judge none → human.
        GroundTruthDoc(
            doc_id="inv-003",
            doc_type="invoice",
            client_id="client-beta",
            pages=_page(
                "Invoice INV-3003 dated 2026-04-01 for project delivery. "
                "Grand total: $500.00 due. Notes: thank you for your business."
            ),
            ground_truth={
                "invoice_number": "INV-3003",
                "total": "$500.00",
                "date": "2026-04-01",
                "notes": "thank you for your business",
            },
            voters=VoterResponses(
                llm_a={
                    "invoice_number": "INV-3003",
                    "total": "$50.00",
                    "date": "2026-04-02",
                    "notes": "thank you for your business",
                },
                llm_b={
                    "invoice_number": "INV-3003",
                    "total": "$50.00",
                    "date": "2026-04-03",
                    "notes": "thank you for your business",
                },
                judge={"total": "$500.00", "date": None},
            ),
        ),
    ]


def _receipt_docs() -> list[GroundTruthDoc]:
    return [
        # 4) Merchant abstained by parser but both LLMs agree (low-stakes) → all accepted.
        GroundTruthDoc(
            doc_id="rcpt-001",
            doc_type="receipt",
            client_id="client-acme",
            pages=_page(
                "Acme Store receipt for your purchase today. "
                "Total: $12.50 paid by card. Date 2026-05-01. Thank you for shopping with us."
            ),
            ground_truth={
                "merchant": "Acme Store",
                "total": "$12.50",
                "date": "2026-05-01",
            },
            voters=VoterResponses(
                llm_a={"merchant": "Acme Store", "total": "$12.50", "date": "2026-05-01"},
                llm_b={"merchant": "Acme Store", "total": "$12.50", "date": "2026-05-01"},
            ),
        ),
        # 5) Merchant: one grounded LLM value wins (low-stakes); total escalates to the judge.
        GroundTruthDoc(
            doc_id="rcpt-002",
            doc_type="receipt",
            client_id="client-beta",
            pages=_page(
                "Beta Mart receipt for groceries. "
                "Total: $30.00 paid in cash. Date 2026-05-10. Please keep this receipt."
            ),
            ground_truth={
                "merchant": "Beta Mart",
                "total": "$30.00",
                "date": "2026-05-10",
            },
            voters=VoterResponses(
                llm_a={"merchant": "Beta Mart", "total": "$3.00", "date": "2026-05-10"},
                llm_b={"merchant": "Gamma Shop", "total": "$3.00", "date": "2026-05-10"},
                judge={"total": "$30.00"},
            ),
        ),
    ]


def build_eval_set() -> EvalSet:
    """The in-memory fixture eval set (schemas + labeled documents)."""
    return EvalSet(
        schemas=(invoice_schema(), receipt_schema()),
        documents=tuple(_invoice_docs() + _receipt_docs()),
    )


CLEAN_SAMPLE_TEXT = (
    "Invoice number INV-9001 dated 2026-06-01 for consulting services provided to the client. "
    "The total amount due is 1450.00 payable within thirty days of the invoice date. "
    "Please remit payment to the account on file and thank you for your business."
)
MESSY_SAMPLE_TEXT = "xqzt (cid:34)(cid:12) wdfgh rrkln zxcvbn qwrtp lkjhgf mnbvcx plkjh zzxq"


def build_labeled_pages() -> LabeledPageSet:
    """The in-memory fixture labeled page set (triage fixture PDFs + inline pages)."""
    return LabeledPageSet(
        pages=(
            LabeledPage(page_id="digital", label=PageLabel.CLEAN, pdf_fixture="digital.pdf"),
            LabeledPage(page_id="scanned", label=PageLabel.MESSY, pdf_fixture="scanned.pdf"),
            LabeledPage(
                page_id="broken_encoding",
                label=PageLabel.MESSY,
                pdf_fixture="broken_encoding.pdf",
            ),
            LabeledPage(
                page_id="mixed-p1", label=PageLabel.CLEAN, pdf_fixture="mixed.pdf", page_index=0
            ),
            LabeledPage(
                page_id="mixed-p2", label=PageLabel.MESSY, pdf_fixture="mixed.pdf", page_index=1
            ),
            LabeledPage(
                page_id="inline-clean-1", label=PageLabel.CLEAN, text_layer=CLEAN_SAMPLE_TEXT
            ),
            LabeledPage(
                page_id="inline-clean-2",
                label=PageLabel.CLEAN,
                text_layer=CLEAN_SAMPLE_TEXT.replace("INV-9001", "INV-9002"),
            ),
            LabeledPage(
                page_id="inline-messy-1", label=PageLabel.MESSY, text_layer=MESSY_SAMPLE_TEXT
            ),
            LabeledPage(page_id="inline-messy-2", label=PageLabel.MESSY, text_layer=""),
        )
    )


def write_fixtures(datasets_dir: str | Path) -> tuple[Path, Path]:
    """Write the eval set and labeled page set JSON into ``datasets_dir``."""
    base = Path(datasets_dir)
    eval_path = dump_json(build_eval_set(), base / "eval_set.json")
    pages_path = dump_json(build_labeled_pages(), base / "labeled_pages.json")
    return eval_path, pages_path
