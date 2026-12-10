"""AI Studio: summaries, comparisons, quizzes, flashcards and extraction."""

from __future__ import annotations

from tests.helpers import personal_workspace, register, upload_pdf_and_index

ANNUAL_REPORT = (
    "Annual Plan Report\n\n"
    "The annual plan costs $1,250.00 and renews on 2026-01-15. Customers may request a "
    "refund within 30 days of purchase. Refunds are processed within five business days. "
    "Support is available at support@docmind.dev or by calling +1 555 0100."
)

ENTERPRISE_BRIEF = (
    "Enterprise Plan Brief\n\n"
    "The enterprise plan costs $9,999.00 per year and includes priority support and a "
    "dedicated success manager. The contract renews on 2027-03-01. Onboarding takes two "
    "weeks and includes a security review."
)


async def _two_documents(client):
    await register(client, full_name="Studio User")
    workspace = await personal_workspace(client)
    annual = await upload_pdf_and_index(
        client, workspace["id"], name="annual.pdf", text=ANNUAL_REPORT
    )
    enterprise = await upload_pdf_and_index(
        client, workspace["id"], name="enterprise.pdf", text=ENTERPRISE_BRIEF
    )
    return workspace, annual, enterprise


async def test_summary_generation(client):
    _, annual, _ = await _two_documents(client)
    response = await client.post(
        "/api/v1/summaries", json={"document_id": annual["id"], "kind": "executive"}
    )
    assert response.status_code == 201, response.text
    summary = response.json()
    assert len(summary["content"]) > 40
    assert summary["provider"] == "extractive"
    assert summary["kind"] == "executive"

    listing = await client.get(f"/api/v1/summaries?document_id={annual['id']}")
    assert listing.status_code == 200
    assert any(item["id"] == summary["id"] for item in listing.json())


async def test_comparison_generation(client):
    _, annual, enterprise = await _two_documents(client)
    response = await client.post(
        "/api/v1/comparisons",
        json={"document_ids": [annual["id"], enterprise["id"]], "focus": "pricing and renewal"},
    )
    assert response.status_code == 201, response.text
    comparison = response.json()
    assert len(comparison["content"]) > 40
    assert set(comparison["document_ids"]) == {annual["id"], enterprise["id"]}


async def test_quiz_flashcards_and_extraction(client):
    _, annual, _ = await _two_documents(client)

    quiz = await client.post(
        "/api/v1/studio/quizzes",
        json={
            "document_id": annual["id"],
            "num_questions": 3,
            "difficulty": "medium",
            "types": ["multiple_choice", "true_false", "short_answer"],
        },
    )
    assert quiz.status_code == 201, quiz.text
    assert len(quiz.json()["items"]) >= 3

    flashcards = await client.post(
        "/api/v1/studio/flashcards",
        json={"document_id": annual["id"], "num_cards": 4},
    )
    assert flashcards.status_code == 201, flashcards.text
    assert len(flashcards.json()["items"]) >= 3

    extraction = await client.post(
        "/api/v1/studio/extractions",
        json={"document_id": annual["id"], "schema_name": "dates_amounts"},
    )
    assert extraction.status_code == 201, extraction.text
    data = extraction.json()["data"]
    assert any("1,250" in str(amount) for amount in data.get("amounts", []))
    assert data.get("dates")


async def test_studio_requires_access_to_the_document(client, second_client):
    _, annual, _ = await _two_documents(client)
    await register(second_client, full_name="Outsider")
    response = await second_client.post(
        "/api/v1/summaries", json={"document_id": annual["id"], "kind": "short"}
    )
    assert response.status_code == 404
