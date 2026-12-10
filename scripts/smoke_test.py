"""End-to-end smoke test against a running API (real database, real embeddings).

Usage (API must be running, default http://127.0.0.1:8000):
    .venv/Scripts/python scripts/smoke_test.py --base-url http://127.0.0.1:8010

This script performs real uploads, background ingestion, hybrid retrieval and
grounded answers. It asserts observable behaviour; it does not mock anything.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import uuid
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "docs" / "sample_documents"
REPORT = SAMPLE / "Q3_Financial_Report.pdf"
VENDOR = SAMPLE / "Vendor_Agreement.pdf"

PASS: list[str] = []
FAIL: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    if condition:
        PASS.append(name)
        print(f"PASS  {name}")
    else:
        FAIL.append(f"{name}: {detail}")
        print(f"FAIL  {name} :: {detail}")


def parse_sse(lines) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    event_name = None
    for line in lines:
        line = line.rstrip("\n")
        if line.startswith("event:"):
            event_name = line.split(":", 1)[1].strip()
        elif line.startswith("data:") and event_name:
            raw = line.split(":", 1)[1].strip()
            try:
                payload = json.loads(raw)
            except json.JSONDecodeError:
                payload = {"raw": raw}
            events.append((event_name, payload))
            event_name = None
    return events


def wait_for_index(client: httpx.Client, document_id: str, timeout: float = 300) -> dict:
    deadline = time.time() + timeout
    last: dict = {}
    while time.time() < deadline:
        response = client.get(f"/api/v1/documents/{document_id}")
        last = response.json()
        if last.get("status") in ("indexed", "failed"):
            return last
        time.sleep(2)
    return last


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    args = parser.parse_args()
    base_url = args.base_url.rstrip("/")
    for path in (REPORT, VENDOR):
        if not path.exists():
            print(f"Missing sample document: {path}. Run scripts/make_sample_documents.py first.")
            return 2

    suffix = uuid.uuid4().hex[:8]
    client = httpx.Client(base_url=base_url, timeout=600, follow_redirects=True)
    other = httpx.Client(base_url=base_url, timeout=60)
    try:
        health = client.get("/api/health")
        check("health endpoint", health.status_code == 200, str(health.text[:200]))

        email = f"demo-{suffix}@docmind.dev"
        register = client.post(
            "/api/v1/auth/register",
            json={"email": email, "password": "DocMind!2026", "full_name": "Demo Analyst"},
        )
        check("register", register.status_code == 201, register.text[:300])
        token = register.json()["access_token"]
        client.headers["Authorization"] = f"Bearer {token}"

        me = client.get("/api/v1/auth/me")
        check("authenticated profile", me.status_code == 200 and me.json()["email"] == email)

        workspaces = client.get("/api/v1/workspaces")
        check("personal workspace created", workspaces.status_code == 200 and len(workspaces.json()) >= 1)
        workspace_id = workspaces.json()[0]["id"]

        bad_upload = client.post(
            f"/api/v1/documents/upload",
            data={"workspace_id": workspace_id},
            files={"files": ("malware.exe", b"MZ\x90\x00", "application/octet-stream")},
        )
        check("unsupported extension rejected", bad_upload.status_code == 415, bad_upload.text[:200])

        upload = client.post(
            f"/api/v1/documents/upload",
            data={"workspace_id": workspace_id, "tags": "finance,quarterly"},
            files={"files": (REPORT.name, REPORT.read_bytes(), "application/pdf")},
        )
        check("PDF upload accepted", upload.status_code == 201, upload.text[:300])
        document = upload.json()[0]["document"]
        document_id = document["id"]
        check("upload queued processing", document["status"] in ("pending", "processing", "indexed"))

        duplicate = client.post(
            f"/api/v1/documents/upload",
            data={"workspace_id": workspace_id},
            files={"files": (REPORT.name, REPORT.read_bytes(), "application/pdf")},
        )
        check(
            "duplicate detection",
            duplicate.status_code == 201 and duplicate.json()[0]["duplicate"] is True,
            duplicate.text[:200],
        )

        indexed = wait_for_index(client, document_id)
        check("document indexed", indexed.get("status") == "indexed", indexed.get("error_message") or str(indexed)[:200])
        check("chunks created", indexed.get("chunk_count", 0) > 0, str(indexed.get("chunk_count")))
        check("pages detected", indexed.get("page_count", 0) >= 3, str(indexed.get("page_count")))

        vendor_upload = client.post(
            f"/api/v1/documents/upload",
            data={"workspace_id": workspace_id},
            files={"files": (VENDOR.name, VENDOR.read_bytes(), "application/pdf")},
        )
        vendor_doc = vendor_upload.json()[0]["document"]
        vendor_indexed = wait_for_index(client, vendor_doc["id"])
        check("second document indexed", vendor_indexed.get("status") == "indexed", vendor_indexed.get("error_message", ""))
        vendor_id = vendor_doc["id"]

        conversation = client.post(
            "/api/v1/conversations",
            json={"workspace_id": workspace_id, "document_ids": [document_id, vendor_id]},
        )
        check("conversation created", conversation.status_code == 201, conversation.text[:200])
        conversation_id = conversation.json()["id"]

        question = "What was total revenue in Q3 and how does it compare with Q2?"
        with client.stream(
            "POST",
            f"/api/v1/conversations/{conversation_id}/messages",
            json={"content": question},
        ) as response:
            events = parse_sse(response.iter_lines())
        names = [name for name, _ in events]
        final = next((data for name, data in events if name == "final"), {})
        done = next((data for name, data in events if name == "done"), {})
        check("SSE stream produced tokens", "token" in names and sum(len(d.get("text", "")) for n, d in events if n == "token") > 40)
        check("grounded answer produced", bool(final.get("citations")), json.dumps(final)[:300])
        check("answer cites the financial report", "financial" in final.get("content", "").lower() or "revenue" in final.get("content", "").lower(), final.get("content", "")[:300])
        check("stream persisted message", bool(done.get("message_id")), str(done)[:200])

        with client.stream(
            "POST",
            f"/api/v1/conversations/{conversation_id}/messages",
            json={"content": "And how did gross margin change?"},
        ) as response:
            follow_events = parse_sse(response.iter_lines())
        follow_meta = next((data for name, data in follow_events if name == "meta"), {})
        follow_final = next((data for name, data in follow_events if name == "final"), {})
        check("follow-up rewritten with context", "context:" in (follow_meta.get("rewritten_query") or ""), str(follow_meta.get("rewritten_query")))
        check("follow-up answered with citations", bool(follow_final.get("citations")), follow_final.get("content", "")[:200])

        detail = client.get(f"/api/v1/conversations/{conversation_id}")
        check(
            "conversation history persists",
            detail.status_code == 200 and len(detail.json()["messages"]) >= 4,
            str(len(detail.json().get("messages", []))) if detail.status_code == 200 else detail.text[:200],
        )
        messages = detail.json()["messages"]
        citations = [c for m in messages for c in m.get("citations", [])]
        check("citations contain real page numbers", any(c.get("page_number") for c in citations), str(citations[:2]))

        if citations:
            first = citations[0]
            if first.get("chunk_id"):
                context = client.get(f"/api/v1/chunks/{first['chunk_id']}")
                check(
                    "citation resolves to source passage",
                    context.status_code == 200 and len(context.json()["chunk"]["content"]) > 20,
                    context.text[:200],
                )

        summary = client.post(
            "/api/v1/summaries",
            json={"document_id": document_id, "kind": "executive"},
        )
        check("executive summary generated", summary.status_code == 201 and len(summary.json()["content"]) > 80, summary.text[:300])

        comparison = client.post(
            "/api/v1/comparisons",
            json={"document_ids": [document_id, vendor_id]},
        )
        check(
            "comparison generated",
            comparison.status_code == 201 and len(comparison.json()["content"]) > 80,
            comparison.text[:300],
        )

        quiz = client.post(
            "/api/v1/studio/quizzes",
            json={"document_id": document_id, "num_questions": 3, "difficulty": "medium", "types": ["multiple_choice", "true_false", "short_answer"]},
        )
        check("quiz generated with items", quiz.status_code == 201 and len(quiz.json()["items"]) >= 3, quiz.text[:300])

        flashcards = client.post(
            "/api/v1/studio/flashcards",
            json={"document_id": document_id, "num_cards": 4},
        )
        check("flashcards generated", flashcards.status_code == 201 and len(flashcards.json()["items"]) >= 3, flashcards.text[:300])

        extraction = client.post(
            "/api/v1/studio/extractions",
            json={"document_id": document_id, "schema_name": "dates_amounts"},
        )
        check("structured extraction generated", extraction.status_code == 201 and extraction.json()["data"].get("amounts"), extraction.text[:300])

        dashboard = client.get(f"/api/v1/analytics/dashboard?workspace_id={workspace_id}")
        check(
            "dashboard reflects real documents",
            dashboard.status_code == 200 and dashboard.json()["stats"]["total_documents"] >= 2,
            dashboard.text[:200],
        )
        analytics = client.get(f"/api/v1/analytics/workspace?workspace_id={workspace_id}&range_days=30")
        check(
            "analytics records chat usage",
            analytics.status_code == 200 and analytics.json()["total_requests"] > 0,
            analytics.text[:300],
        )
        check(
            "analytics reports latency samples",
            analytics.status_code == 200 and analytics.json()["latency"]["count"] > 0,
            analytics.text[:200],
        )

        # Cross-user isolation
        other_email = f"intruder-{suffix}@docmind.dev"
        register_other = other.post(
            "/api/v1/auth/register",
            json={"email": other_email, "password": "DocMind!2026", "full_name": "Other User"},
        )
        other.headers["Authorization"] = f"Bearer {register_other.json()['access_token']}"
        cross_doc = other.get(f"/api/v1/documents/{document_id}")
        cross_conv = other.get(f"/api/v1/conversations/{conversation_id}")
        cross_ws = other.get(f"/api/v1/workspaces/{workspace_id}")
        check("cross-user document access blocked", cross_doc.status_code == 404, str(cross_doc.status_code))
        check("cross-user conversation access blocked", cross_conv.status_code == 404, str(cross_conv.status_code))
        check("cross-user workspace access blocked", cross_ws.status_code == 404, str(cross_ws.status_code))

        refresh = client.post("/api/v1/auth/refresh")
        check("refresh token rotation", refresh.status_code == 200 and bool(refresh.json().get("access_token")), refresh.text[:200])
        client.headers["Authorization"] = f"Bearer {refresh.json()['access_token']}"

        removal = client.delete(f"/api/v1/documents/{document_id}")
        check("document deletion", removal.status_code == 200, removal.text[:200])
        gone = client.get(f"/api/v1/documents/{document_id}")
        check("deleted document unavailable", gone.status_code == 404, str(gone.status_code))
        if citations and citations[0].get("chunk_id"):
            chunk_gone = client.get(f"/api/v1/chunks/{citations[0]['chunk_id']}")
            check("deleted chunks removed", chunk_gone.status_code == 404, str(chunk_gone.status_code))

        logout = client.post("/api/v1/auth/logout")
        check("logout", logout.status_code == 200, logout.text[:200])
        refresh_after = client.post("/api/v1/auth/refresh")
        check("refresh rejected after logout", refresh_after.status_code == 401, str(refresh_after.status_code))

        print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
        for failure in FAIL:
            print(f"  FAILED: {failure}")
        return 0 if not FAIL else 1
    finally:
        client.close()
        other.close()


if __name__ == "__main__":
    sys.exit(main())
