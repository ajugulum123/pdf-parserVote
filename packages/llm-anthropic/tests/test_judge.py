"""Judge behaviour: constrained choice, grounding carry-through, image request shape."""

import asyncio
import base64
from typing import cast

from anthropic import AsyncAnthropic
from anthropic_doubles import FakeAnthropic, make_response

from pdf_extract_core.adapters.llm import JudgeCandidate
from pdf_extract_core.models.decision import GroundingResult, GroundingStatus
from pdf_extract_core.models.geometry import BoundingBox
from pdf_extract_llm_anthropic import AnthropicLlmProvider

_CANDIDATES = (
    JudgeCandidate(candidate_id="c1", value="INV-42"),
    JudgeCandidate(candidate_id="c2", value="INV-43"),
)
_BBOX = BoundingBox(x0=1, y0=2, x1=3, y1=4)
_GROUNDING = (
    GroundingResult(status=GroundingStatus.FOUND, page_number=7, bbox=_BBOX, snippet="INV-42"),
    GroundingResult(status=GroundingStatus.NOT_FOUND),
)


def _provider(fake: FakeAnthropic) -> AnthropicLlmProvider:
    return AnthropicLlmProvider(
        model_name="claude-opus-5-5",
        prompt_version="judge-v1",
        role="judge",
        client=cast(AsyncAnthropic, fake),
    )


def test_judge_picks_candidate_and_carries_grounding() -> None:
    fake = FakeAnthropic(
        responses=[
            make_response(
                '"candidate_id": "c1", "snippet": "INV-42", "reason": "clear"}', output_tokens=12
            )
        ]
    )
    out = asyncio.run(_provider(fake).judge(_CANDIDATES, b"crop", _GROUNDING))

    assert out.result.chosen_value == "INV-42"
    assert out.result.page_number == 7
    assert out.result.bbox == _BBOX
    assert out.result.snippet == "INV-42"
    assert out.usage.output_tokens == 12


def test_judge_none_choice() -> None:
    fake = FakeAnthropic(
        responses=[make_response('"candidate_id": null, "reason": "unsupported"}')]
    )
    out = asyncio.run(_provider(fake).judge(_CANDIDATES, b"crop", _GROUNDING))
    assert out.result.chose_none


def test_judge_never_invents_unknown_id() -> None:
    fake = FakeAnthropic(responses=[make_response('"candidate_id": "c99", "reason": "oops"}')])
    out = asyncio.run(_provider(fake).judge(_CANDIDATES, b"crop", _GROUNDING))
    assert out.result.chosen_value is None


def test_judge_malformed_output_is_none() -> None:
    fake = FakeAnthropic(responses=[make_response("not json")])
    out = asyncio.run(_provider(fake).judge(_CANDIDATES, b"crop", _GROUNDING))
    assert out.result.chosen_value is None
    assert out.result.reason == "malformed judge output"


def test_judge_choice_is_order_independent() -> None:
    shuffled = (_CANDIDATES[1], _CANDIDATES[0])
    shuffled_grounding = (_GROUNDING[1], _GROUNDING[0])
    fake = FakeAnthropic(responses=[make_response('"candidate_id": "c1", "reason": "x"}')])
    out = asyncio.run(_provider(fake).judge(shuffled, b"crop", shuffled_grounding))
    # c1 maps to INV-42 regardless of position, with its own grounding (page 7).
    assert out.result.chosen_value == "INV-42"
    assert out.result.page_number == 7


def test_judge_request_sends_crop_as_base64_image() -> None:
    fake = FakeAnthropic(responses=[make_response('"candidate_id": null}')])
    asyncio.run(_provider(fake).judge(_CANDIDATES, b"crop-bytes", _GROUNDING))

    (call,) = fake.calls
    assert "tools" not in call
    content = call["messages"][0]["content"]
    text_block, image_block = content
    assert "c1" in text_block["text"] and "c2" in text_block["text"]
    assert image_block["type"] == "image"
    assert image_block["source"]["media_type"] == "image/png"
    assert image_block["source"]["data"] == base64.b64encode(b"crop-bytes").decode("ascii")
