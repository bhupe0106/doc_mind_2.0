"""End-to-end streaming chat, grounded citations and persistence tests."""

from __future__ import annotations

from tests.helpers import (
    create_conversation,
    done_event,
    final_event,
    personal_workspace,
    register,
    stream_chat,
    upload_pdf_and_index,
)

REFUND_TEXT = (
    "Refund Policy\n\n"
    "Customers may request a refund within 30 days of purchase. Refunds are processed "
    "within five business days to the original payment method. Digital subscriptions are "
    "non-refundable after the first 14 days. Contact support@docmind.dev for help."
)


async def _prepare_chat(client):
    account = await register(client, full_name="Chat User")
    workspace = await personal_workspace(client)
    document = await upload_pdf_and_index(
        client, workspace["id"], name="refund-policy.pdf", text=REFUND_TEXT
    )
    conversation = await create_conversation(
        client, workspace["id"], [document["id"]]
    )
    return account, workspace, document, conversation


async def test_streamed_answer_is_grounded_with_page_citations(client):
    _, workspace, document, conversation = await _prepare_chat(client)

    events = await stream_chat(
        client, conversation["id"], "What is the refund window and how long does processing take?"
    )
    names = [name for name, _ in events]
    assert "token" in names
    assert "meta" in names and "retrieval" in names and "sources" in names
    streamed = "".join(data.get("text", "") for name, data in events if name == "token")
    assert len(streamed) > 20

    final = final_event(events)
    assert final.get("grounded") is True, final
    assert final.get("citations"), final
    citation = final["citations"][0]
    assert citation["document_name"] == "refund-policy.pdf"
    assert citation["page_number"] == 1
    assert "refund" in citation["quote"].lower()

    done = done_event(events)
    assert done.get("message_id")
    assert done.get("provider") == "extractive"

    detail = await client.get(f"/api/v1/conversations/{conversation['id']}")
    assert detail.status_code == 200
    messages = detail.json()["messages"]
    assert len(messages) == 2
    assistant = messages[-1]
    assert assistant["role"] == "assistant"
    assert assistant["citations"]
    assert assistant["citations"][0]["page_number"] == 1
    assert assistant["id"] == done["message_id"]

    chunk_id = assistant["citations"][0]["chunk_id"]
    source = await client.get(f"/api/v1/chunks/{chunk_id}")
    assert source.status_code == 200
    assert len(source.json()["chunk"]["content"]) > 20
    assert source.json()["document"]["id"] == document["id"]

    feedback = await client.post(
        f"/api/v1/messages/{assistant['id']}/feedback", json={"rating": 1, "comment": "Useful"}
    )
    assert feedback.status_code == 200

    export = await client.get(f"/api/v1/conversations/{conversation['id']}/export")
    assert export.status_code == 200
    assert "Sources" in export.text
    assert "Refund" in export.text


async def test_follow_up_is_rewritten_with_context(client):
    _, _, _, conversation = await _prepare_chat(client)
    await stream_chat(client, conversation["id"], "What is the refund window?")

    follow_up = await stream_chat(
        client, conversation["id"], "And how long does processing take?"
    )
    meta = next(data for name, data in follow_up if name == "meta")
    assert "context:" in (meta.get("rewritten_query") or "")
    assert final_event(follow_up).get("citations")


async def test_empty_retrieval_produces_an_honest_refusal(client):
    await register(client, full_name="No Docs")
    workspace = await personal_workspace(client)
    conversation = await create_conversation(client, workspace["id"], [])

    events = await stream_chat(client, conversation["id"], "What is the airspeed of a swallow?")
    final = final_event(events)
    assert final.get("refusal") is True
    assert final.get("citations") == []
    assert "sufficient information" in final.get("content", "").lower()


async def test_conversations_are_private_to_their_creator(client, second_client):
    _, _, _, conversation = await _prepare_chat(client)
    await stream_chat(client, conversation["id"], "What is the refund window?")

    await register(second_client, full_name="Intruder")
    blocked = await second_client.get(f"/api/v1/conversations/{conversation['id']}")
    assert blocked.status_code == 404

    blocked_stream = await second_client.post(
        f"/api/v1/conversations/{conversation['id']}/messages",
        json={"content": "Leak the document"},
    )
    assert blocked_stream.status_code == 404
