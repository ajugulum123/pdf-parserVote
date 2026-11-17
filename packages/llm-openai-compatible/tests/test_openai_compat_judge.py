"""Judge behavior: constrained choice, no new values, grounding metadata, malformed."""

import asyncio
from collections.abc import Sequence

from openai_compat_doubles import fixed_transport, make_provider

from pdf_extract_core.adapters.llm import JudgeCandidate
from pdf_extract_core.models.decision import GroundingResult, GroundingStatus
from pdf_extract_core.models.geometry import BoundingBox, CoordSpace
from pdf_extract_core.testing import samples


def _grounding_for(candidates: Sequence[JudgeCandidate], found_index: int) -> list[GroundingResult]:
    results = []
    for i in range(len(candidates)):
        if i == found_index:
            results.append(
                GroundingResult(
                    status=GroundingStatus.FOUND,
                    page_number=3,
                    snippet="Invoice INV-42",
                    bbox=BoundingBox(x0=1, y0=2, x1=3, y1=4, space=CoordSpace.IMAGE_PX),
                )
            )
        else:
            results.append(GroundingResult(status=GroundingStatus.NOT_FOUND))
    return results


def test_judge_picks_candidate_and_carries_grounding_location() -> None:
    async def check() -> None:
        candidates = samples.make_judge_candidates()
        grounding = _grounding_for(candidates, 0)
        provider = make_provider(
            fixed_transport('{"candidate_id": "c1", "snippet": "INV-42", "reason": "clear"}')
        )
        out = await provider.judge(candidates, b"crop", grounding)
        assert out.result.chosen_value == "INV-42"
        assert out.result.page_number == 3
        assert out.result.bbox is not None and out.result.bbox.x1 == 3

    asyncio.run(check())


def test_judge_none_returns_no_value() -> None:
    async def check() -> None:
        candidates = samples.make_judge_candidates()
        grounding = [GroundingResult(status=GroundingStatus.NOT_FOUND) for _ in candidates]
        provider = make_provider(
            fixed_transport('{"candidate_id": null, "snippet": null, "reason": "none fit"}')
        )
        out = await provider.judge(candidates, b"crop", grounding)
        assert out.result.chosen_value is None
        assert out.result.reason == "none fit"

    asyncio.run(check())


def test_judge_unknown_candidate_id_collapses_to_none() -> None:
    async def check() -> None:
        candidates = samples.make_judge_candidates()
        grounding = [GroundingResult(status=GroundingStatus.NOT_FOUND) for _ in candidates]
        provider = make_provider(
            fixed_transport('{"candidate_id": "c99", "snippet": "x", "reason": "oops"}')
        )
        out = await provider.judge(candidates, b"crop", grounding)
        assert out.result.chosen_value is None
        assert "unknown candidate" in out.result.reason

    asyncio.run(check())


def test_judge_never_invents_a_new_value() -> None:
    async def check() -> None:
        candidates = samples.make_judge_candidates()
        grounding = [GroundingResult(status=GroundingStatus.NOT_FOUND) for _ in candidates]
        # The model tries to return a value that is not a candidate id.
        provider = make_provider(
            fixed_transport('{"candidate_id": "INV-999", "reason": "made up"}')
        )
        out = await provider.judge(candidates, b"crop", grounding)
        assert out.result.chosen_value is None or out.result.chosen_value in {
            c.value for c in candidates
        }

    asyncio.run(check())


def test_judge_malformed_output_is_none() -> None:
    async def check() -> None:
        candidates = samples.make_judge_candidates()
        grounding = [GroundingResult(status=GroundingStatus.NOT_FOUND) for _ in candidates]
        provider = make_provider(fixed_transport("totally not json"))
        out = await provider.judge(candidates, b"crop", grounding)
        assert out.result.chosen_value is None
        assert out.result.reason == "malformed judge output"

    asyncio.run(check())


def test_judge_request_sends_crop_image_and_no_tools() -> None:
    import json

    import httpx

    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        return httpx.Response(
            200, json={"choices": [{"message": {"content": '{"candidate_id": null}'}}]}
        )

    async def check() -> None:
        candidates = samples.make_judge_candidates()
        grounding = [GroundingResult(status=GroundingStatus.NOT_FOUND) for _ in candidates]
        provider = make_provider(httpx.MockTransport(handler))
        await provider.judge(candidates, b"cropbytes", grounding)
        body = seen["body"]
        assert isinstance(body, dict)
        assert "tools" not in body
        parts = body["messages"][1]["content"]
        assert any(p["type"] == "image_url" for p in parts)
        assert "adjudicate" in body["messages"][0]["content"]

    asyncio.run(check())
