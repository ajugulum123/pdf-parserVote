"""End-to-end Phase-4 paths through the real pipeline: crop, no-new-values, every review reason.

These complement the Phase-1/3 pipeline tests by exercising the judge and human-review logic
that Phase 4 made real: the judge is shown a cropped region, a value it invents is refused,
and all three routes into human review are reached.
"""

import asyncio
from collections.abc import Sequence
from datetime import UTC, datetime

import fitz

from pdf_extract_core.adapters.llm import JudgeCandidate, JudgeOutput
from pdf_extract_core.models.audit import AuditRecord, ComponentVersion
from pdf_extract_core.models.decision import (
    DecisionPath,
    GroundingResult,
    JudgeResult,
)
from pdf_extract_core.models.document import (
    Document,
    OcrResult,
    OcrWord,
    Page,
    TriageBand,
    TriageResult,
    document_id,
)
from pdf_extract_core.models.geometry import BoundingBox
from pdf_extract_core.models.schema import FieldSchema, FieldSpec, FieldType, Normalization
from pdf_extract_core.pipeline import PipelineDeps, run
from pdf_extract_core.testing import samples
from pdf_extract_core.testing.fakes import (
    FakeBlobStore,
    FakeLlmProvider,
    FakeOcrEngine,
    FakeRecordStore,
    FakeReviewQueue,
)
from pdf_extract_core.voting.policy import VotingPolicy

DOC_ID = document_id(b"phase4")
IMAGE_KEY = "docs/phase4/page-1.png"


class RecordingJudge(FakeLlmProvider):
    """A fake judge that records the crop and candidates it was given."""

    def __init__(self, **kwargs: object) -> None:
        super().__init__(role="judge", model_name="claude-opus-5-5", **kwargs)  # type: ignore[arg-type]
        self.crops: list[bytes] = []
        self.candidate_sets: list[tuple[str, ...]] = []

    async def judge(
        self,
        candidates: Sequence[JudgeCandidate],
        crop: bytes,
        grounding: Sequence[GroundingResult],
    ) -> JudgeOutput:
        self.crops.append(crop)
        self.candidate_sets.append(tuple(c.value for c in candidates))
        return await super().judge(candidates, crop, grounding)


def _real_png(width: int = 400, height: int = 300) -> bytes:
    doc = fitz.open()
    page = doc.new_page(width=width, height=height)
    page.insert_text((20, 150), "amount region")
    png = bytes(page.get_pixmap(dpi=72).tobytes("png"))
    doc.close()
    return png


def _schema(*, critical: bool = True) -> FieldSchema:
    return FieldSchema(
        doc_type="memo",
        fields=(
            FieldSpec(
                name="amount",
                type=FieldType.STRING,
                normalization=Normalization.TRIM_CASEFOLD,
                critical=critical,
            ),
        ),
    )


def _document(*, ocr: OcrResult | None, text: str) -> Document:
    page = Page(
        page_number=1,
        image_key=IMAGE_KEY,
        image_width=400,
        image_height=300,
        dpi=72,
        text_layer=text,
        ocr=ocr,
        triage=TriageResult(band=TriageBand.MESSY, score=0.7, reason="t"),
    )
    return Document(
        document_id=DOC_ID,
        client_id="c",
        pages=(page,),
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
    )


def _deps(
    *,
    a_val: str | None,
    b_val: str | None,
    judge: FakeLlmProvider,
    blob: FakeBlobStore,
    record: FakeRecordStore,
    review: FakeReviewQueue,
    policy: VotingPolicy,
) -> PipelineDeps:
    return PipelineDeps(
        ocr=FakeOcrEngine(),
        llm_a=FakeLlmProvider(
            role="llm_a", model_name="claude-sonnet-5-5", values={"amount": a_val}
        ),
        llm_b=FakeLlmProvider(role="llm_b", model_name="gemini-sample", values={"amount": b_val}),
        judge=judge,
        blob=blob,
        record=record,
        review=review,
        pricebook=samples.make_price_book(),
        models=samples.make_model_config(),
        pdf_library=ComponentVersion(name="pymupdf", version="1.24.0"),
        policy=policy,
    )


def _run(
    *,
    a_val: str | None,
    b_val: str | None,
    judge: FakeLlmProvider,
    ocr: OcrResult | None,
    text: str,
    png: bytes,
    critical: bool = True,
    policy: VotingPolicy | None = None,
    review_value: str | None = "resolved",
) -> tuple[AuditRecord, FakeReviewQueue]:
    blob = FakeBlobStore()
    record = FakeRecordStore()
    review = FakeReviewQueue()
    review.preload(
        samples.make_review_decision(f"{DOC_ID}:amount").model_copy(
            update={"chosen_value": review_value}
        )
    )
    deps = _deps(
        a_val=a_val,
        b_val=b_val,
        judge=judge,
        blob=blob,
        record=record,
        review=review,
        policy=policy or VotingPolicy(),
    )

    async def go() -> AuditRecord:
        await blob.put(IMAGE_KEY, png, "image/png")
        return await run(_document(ocr=ocr, text=text), _schema(critical=critical), deps)

    return asyncio.run(go()), review


def _ocr_with_box(text: str, box: BoundingBox) -> OcrResult:
    return OcrResult(words=(OcrWord(text=text, bbox=box, confidence=0.95),))


def test_judge_sees_a_cropped_region() -> None:
    png = _real_png()
    box = BoundingBox(x0=50, y0=100, x1=130, y1=140)
    judge = RecordingJudge(judge_accepts=["1250"])
    audit, _ = _run(
        a_val="1250",
        b_val="1299",
        judge=judge,
        ocr=_ocr_with_box("1250", box),
        text="statement 1250 only",
        png=png,
        policy=VotingPolicy(),
    )
    assert audit.field_decisions[0].path is DecisionPath.JUDGE
    assert judge.crops, "judge was called"
    crop = judge.crops[0]
    assert crop != png  # a real sub-region was cut, not the whole page
    out = fitz.open(stream=crop, filetype="png")
    rect = out[0].rect
    out.close()
    assert rect.width < 400 and rect.height < 300


def test_judge_candidates_are_anonymized() -> None:
    judge = RecordingJudge(judge_accepts=["1250"])
    _run(
        a_val="1250",
        b_val="1299",
        judge=judge,
        ocr=_ocr_with_box("1250", BoundingBox(x0=10, y0=10, x1=60, y1=40)),
        text="1250 only",
        png=_real_png(),
        policy=VotingPolicy(),
    )
    # The judge only ever receives candidate values, never sources or counts.
    assert set(judge.candidate_sets[0]) == {"1250", "1299"}


def test_invented_value_is_refused_and_goes_to_human() -> None:
    judge = RecordingJudge(judge_result=JudgeResult(chosen_value="9999", snippet="9999"))
    audit, review = _run(
        a_val="1250",
        b_val="1299",
        judge=judge,
        ocr=_ocr_with_box("1250", BoundingBox(x0=10, y0=10, x1=60, y1=40)),
        text="1250 only",
        png=_real_png(),
        policy=VotingPolicy(),
    )
    decision = audit.field_decisions[0]
    assert decision.path is DecisionPath.HUMAN
    assert decision.judge is not None and decision.judge.chosen_value is None
    assert [i.field_name for i in review.enqueued] == ["amount"]
    judge_gate = next(g for g in audit.gate_decisions if g.gate == "judge")
    assert judge_gate.outcome == "judge_none"


def test_review_reason_judge_none() -> None:
    judge = RecordingJudge(judge_accepts=[])  # never accepts → none
    audit, review = _run(
        a_val="1250",
        b_val="1299",
        judge=judge,
        ocr=_ocr_with_box("1250", BoundingBox(x0=10, y0=10, x1=60, y1=40)),
        text="1250 only",
        png=_real_png(),
        policy=VotingPolicy(),
    )
    assert audit.field_decisions[0].path is DecisionPath.HUMAN
    assert any(g.gate == "judge" and g.outcome == "judge_none" for g in audit.gate_decisions)
    assert [i.field_name for i in review.enqueued] == ["amount"]


def test_review_reason_judge_ungrounded() -> None:
    # Judge picks a candidate that is nowhere on the page → ungrounded → human.
    judge = RecordingJudge(judge_accepts=["AAA"])
    audit, review = _run(
        a_val="AAA",
        b_val="BBB",
        judge=judge,
        ocr=None,
        text="nothing relevant here",
        png=_real_png(),
        policy=VotingPolicy(),
    )
    assert audit.field_decisions[0].path is DecisionPath.HUMAN
    assert any(g.gate == "judge" and g.outcome == "judge_ungrounded" for g in audit.gate_decisions)
    assert [i.field_name for i in review.enqueued] == ["amount"]


def test_review_reason_judge_resolved_critical() -> None:
    # A grounded judge pick on a critical field still goes to a human when policy requires it.
    from pdf_extract_core.judge.policy import JudgePolicy

    judge = RecordingJudge(judge_accepts=["1250"])
    audit, review = _run(
        a_val="1250",
        b_val="1299",
        judge=judge,
        ocr=_ocr_with_box("1250", BoundingBox(x0=10, y0=10, x1=60, y1=40)),
        text="1250 only",
        png=_real_png(),
        critical=True,
        policy=VotingPolicy(judge=JudgePolicy(review_judge_resolved_critical=True)),
    )
    decision = audit.field_decisions[0]
    assert decision.path is DecisionPath.HUMAN
    assert decision.judge is not None and decision.judge.chosen_value == "1250"
    assert any(
        g.gate == "judge" and g.outcome == "judge_resolved_critical" for g in audit.gate_decisions
    )
    assert [i.field_name for i in review.enqueued] == ["amount"]
