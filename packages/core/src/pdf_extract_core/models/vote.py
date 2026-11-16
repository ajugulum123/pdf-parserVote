"""Per-field votes from the three independent voters.

A :class:`Vote` carries either a value (raw plus its normalized form) or an abstention
with a reason. A voter that finds nothing, or whose value fails the field's validation,
**abstains** — it never votes "no". The two LLM voters never see each other's answers.
"""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, model_validator


class VoteSource(StrEnum):
    """Which voter produced a vote."""

    PARSER = "parser"
    LLM_A = "llm_a"
    LLM_B = "llm_b"


class Vote(BaseModel):
    """One voter's answer for one field.

    Use :meth:`value` or :meth:`abstain` to build instances; the validator enforces
    that a vote is exactly one of the two.
    """

    model_config = ConfigDict(frozen=True)

    source: VoteSource
    abstained: bool = False
    raw_value: str | None = None
    normalized_value: str | None = None
    abstain_reason: str | None = None
    snippet: str | None = None
    page_number: int | None = None

    @model_validator(mode="after")
    def _check_shape(self) -> "Vote":
        if self.abstained:
            if self.raw_value is not None or self.normalized_value is not None:
                raise ValueError("an abstaining vote carries no value")
            if not self.abstain_reason:
                raise ValueError("an abstaining vote needs a reason")
        else:
            if self.raw_value is None:
                raise ValueError("a non-abstaining vote needs a raw_value")
            if self.abstain_reason is not None:
                raise ValueError("a non-abstaining vote has no abstain_reason")
        return self

    @classmethod
    def value(
        cls,
        source: VoteSource,
        raw_value: str,
        normalized_value: str,
        *,
        snippet: str | None = None,
        page_number: int | None = None,
    ) -> "Vote":
        """Build a vote that carries a value."""
        return cls(
            source=source,
            raw_value=raw_value,
            normalized_value=normalized_value,
            snippet=snippet,
            page_number=page_number,
        )

    @classmethod
    def abstain(cls, source: VoteSource, reason: str) -> "Vote":
        """Build an abstaining vote."""
        return cls(source=source, abstained=True, abstain_reason=reason)
