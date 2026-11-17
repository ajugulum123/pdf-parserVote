"""HTTP-level tests: the full start → suspend → resume → complete cycle via TestClient.

The client is used as a context manager so one persistent event loop serves every request
and the background pipeline task survives across requests (start, poll, resolve).
"""

from collections.abc import Iterator

import pytest
import support
from fastapi.testclient import TestClient

from pdf_extract_service import create_app


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(create_app()) as test_client:
        yield test_client


def test_healthz(client: TestClient) -> None:
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_run_completes_without_review(client: TestClient) -> None:
    response = client.post("/v1/runs", json=support.agreeing_run_payload())
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "completed"
    assert body["pending_reviews"] == []
    audit = body["audit"]
    assert audit is not None
    paths = {d["field_name"]: d["path"] for d in audit["field_decisions"]}
    assert paths == {"invoice_number": "accepted", "total": "accepted", "notes": "accepted"}


def test_run_suspends_then_resumes_to_completion(client: TestClient) -> None:
    start = client.post("/v1/runs", json=support.escalating_run_payload())
    assert start.status_code == 200
    started = start.json()
    assert started["status"] == "awaiting_review"
    assert len(started["pending_reviews"]) == 1
    item = started["pending_reviews"][0]
    assert item["field_name"] == "invoice_number"
    assert set(item["candidates"]) == {"INV-42", "INV-99"}
    run_id = started["run_id"]

    # Polling the run while suspended reports the same pending review.
    polled = client.get(f"/v1/runs/{run_id}").json()
    assert polled["status"] == "awaiting_review"
    assert polled["pending_reviews"][0]["item_id"] == item["item_id"]

    # The reviewer resolves the field; the run resumes and completes.
    resume = client.post(
        f"/v1/runs/{run_id}/reviews",
        json={"item_id": item["item_id"], "chosen_value": "INV-42", "reviewer_id": "alex"},
    )
    assert resume.status_code == 200
    done = resume.json()
    assert done["status"] == "completed"
    decisions = {d["field_name"]: d for d in done["audit"]["field_decisions"]}
    assert decisions["invoice_number"]["path"] == "human"
    assert decisions["invoice_number"]["final_value"] == "INV-42"
    assert decisions["invoice_number"]["review"]["reviewer_id"] == "alex"
    assert decisions["total"]["path"] == "accepted"


def test_get_unknown_run_is_404(client: TestClient) -> None:
    assert client.get("/v1/runs/does-not-exist").status_code == 404


def test_review_unknown_run_is_404(client: TestClient) -> None:
    response = client.post(
        "/v1/runs/nope/reviews",
        json={"item_id": "x", "chosen_value": "y", "reviewer_id": "alex"},
    )
    assert response.status_code == 404


def test_review_already_resolved_item_is_409(client: TestClient) -> None:
    started = client.post("/v1/runs", json=support.escalating_run_payload()).json()
    run_id = started["run_id"]
    item_id = started["pending_reviews"][0]["item_id"]
    first = client.post(
        f"/v1/runs/{run_id}/reviews",
        json={"item_id": item_id, "chosen_value": "INV-42", "reviewer_id": "alex"},
    )
    assert first.status_code == 200
    second = client.post(
        f"/v1/runs/{run_id}/reviews",
        json={"item_id": item_id, "chosen_value": "INV-99", "reviewer_id": "sam"},
    )
    assert second.status_code == 409


def test_validate_endpoint_reports_core_violations(client: TestClient) -> None:
    payload = {
        "schema": support.single_field_schema().model_dump(mode="json", by_alias=True),
        "values": {"invoice_id": "BAD-1"},
        "ruleset": {
            "by_doc_type": {
                "invoice": [{"kind": "pattern", "field": "invoice_id", "pattern": r"INV-\d+"}]
            }
        },
    }
    response = client.post("/v1/validate", json=payload)
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is False
    assert any("pattern:invoice_id" in issue for issue in body["issues"])


def test_validate_endpoint_ok_when_no_rules(client: TestClient) -> None:
    payload = {
        "schema": support.single_field_schema().model_dump(mode="json", by_alias=True),
        "values": {"invoice_id": "INV-7"},
    }
    body = client.post("/v1/validate", json=payload).json()
    assert body == {"ok": True, "issues": []}
