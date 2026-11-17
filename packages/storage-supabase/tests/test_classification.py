"""Question-classification tests for the retrieval router (pure, no database)."""

import pytest

from pdf_extract_storage_supabase import QuestionKind, classify_question


@pytest.mark.parametrize(
    "question",
    [
        "How much did Acme invoice in Q3?",
        "What is the total amount owed?",
        "How many invoices did we receive?",
        "Count the invoices between January and March",
    ],
)
def test_structured_questions(question: str) -> None:
    assert classify_question(question) == QuestionKind.STRUCTURED


@pytest.mark.parametrize(
    "question",
    [
        "What does the late-payment clause say?",
        "Explain the warranty terms",
        "Which section covers termination?",
        "Describe the delivery conditions",
    ],
)
def test_unstructured_questions(question: str) -> None:
    assert classify_question(question) == QuestionKind.UNSTRUCTURED


@pytest.mark.parametrize(
    "question",
    [
        "How much did Acme invoice, and what do the payment terms say?",
        "What is the total and explain the late fees",
    ],
)
def test_mixed_questions(question: str) -> None:
    assert classify_question(question) == QuestionKind.MIXED


def test_unclassified_defaults_to_unstructured() -> None:
    assert classify_question("Acme Corporation") == QuestionKind.UNSTRUCTURED
