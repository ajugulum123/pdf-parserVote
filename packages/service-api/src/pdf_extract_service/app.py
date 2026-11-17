"""FastAPI application exposing the core pipeline as a run with a review suspend/resume seam.

Routes (all under ``/v1`` except health):

- ``GET  /healthz``                    — liveness.
- ``POST /v1/runs``                    — start a run; returns its settled state.
- ``GET  /v1/runs/{run_id}``           — current run state.
- ``POST /v1/runs/{run_id}/reviews``   — resolve a pending review; returns the new state.
- ``POST /v1/validate``                — Phase-5 validation (passthrough until it lands).

The service holds no business logic: voting, grounding, the judge and human-review routing
all live in :mod:`pdf_extract_core`. This layer only wires adapters, starts the run and
exposes the human-review seam over HTTP.
"""

from fastapi import FastAPI, HTTPException

from pdf_extract_core.validation import validate
from pdf_extract_service.models import (
    ReviewSubmission,
    RunRequest,
    RunState,
    ValidationRequest,
    ValidationResponse,
)
from pdf_extract_service.runs import ReviewNotPendingError, RunManager

__all__ = ["create_app", "serve"]


def create_app() -> FastAPI:
    """Build a FastAPI app with a fresh in-process :class:`RunManager`."""
    app = FastAPI(
        title="pdf-extract service API",
        version="0.0.0",
        summary="Core pipeline runner with a human-review suspend/resume seam.",
    )
    manager = RunManager()

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/v1/runs", response_model=RunState)
    async def start_run(request: RunRequest) -> RunState:
        return await manager.start(request)

    @app.get("/v1/runs/{run_id}", response_model=RunState)
    async def get_run(run_id: str) -> RunState:
        state = manager.get(run_id)
        if state is None:
            raise HTTPException(status_code=404, detail=f"unknown run {run_id!r}")
        return state

    @app.post("/v1/runs/{run_id}/reviews", response_model=RunState)
    async def submit_review(run_id: str, submission: ReviewSubmission) -> RunState:
        try:
            state = await manager.submit_review(
                run_id,
                item_id=submission.item_id,
                chosen_value=submission.chosen_value,
                reviewer_id=submission.reviewer_id,
                note=submission.note,
            )
        except ReviewNotPendingError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        if state is None:
            raise HTTPException(status_code=404, detail=f"unknown run {run_id!r}")
        return state

    @app.post("/v1/validate", response_model=ValidationResponse)
    async def validate_values(request: ValidationRequest) -> ValidationResponse:
        # Runs the Phase-5 core validation rules over the settled values. This is the
        # stateless validation gate the workflow calls; failures found here mirror what
        # in-run validation (the run's ruleset) already routes to review.
        report = validate(
            request.schema_.doc_type,
            request.values,
            request.schema_,
            request.ruleset.to_core(),
        )
        return ValidationResponse(
            ok=report.ok,
            issues=tuple(f"{v.rule}: {v.message}" for v in report.violations),
        )

    return app


def serve() -> None:  # pragma: no cover - thin runner, exercised only when run as a server
    """Run the service with uvicorn (host/port from ``PDF_EXTRACT_SERVICE_*`` env vars)."""
    import os

    import uvicorn

    host = os.environ.get("PDF_EXTRACT_SERVICE_HOST", "127.0.0.1")
    port = int(os.environ.get("PDF_EXTRACT_SERVICE_PORT", "8099"))
    uvicorn.run(create_app(), host=host, port=port)
