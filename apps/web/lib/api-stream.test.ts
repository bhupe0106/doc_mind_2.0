import { afterEach, describe, expect, it, vi } from "vitest";
import { streamChat } from "@/lib/api";

function sseResponse(chunks: string[]): Response {
  const encoder = new TextEncoder();
  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(encoder.encode(chunk));
      controller.close();
    },
  });
  return new Response(stream, {
    status: 200,
    headers: { "content-type": "text/event-stream" },
  });
}

describe("streamChat SSE parsing", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("dispatches named events split across transport chunks", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      sseResponse([
        "event: token\ndata: {\"text\":\"Hel",
        "lo\"}\n\n",
        "event: citation\ndata: {\"page\":1}\n\n",
        "event: done\ndata: {}\n\n",
      ]),
    );
    vi.stubGlobal("fetch", fetchMock);

    const events: Array<[string, Record<string, unknown>]> = [];
    await streamChat("conversation-1", { content: "hi" }, { onEvent: (event, data) => events.push([event, data]) });

    expect(events).toEqual([
      ["token", { text: "Hello" }],
      ["citation", { page: 1 }],
      ["done", {}],
    ]);
  });

  it("falls back to raw text when data is not JSON", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(sseResponse(["event: error\ndata: upstream failed\n\n"])),
    );

    const events: Array<[string, Record<string, unknown>]> = [];
    await streamChat("conversation-2", { content: "hi" }, { onEvent: (event, data) => events.push([event, data]) });

    expect(events).toEqual([["error", { text: "upstream failed" }]]);
  });

  it("throws a readable error on non-OK responses", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ detail: "Conversation not found" }), {
          status: 404,
          headers: { "content-type": "application/json" },
        }),
      ),
    );

    await expect(
      streamChat("missing", { content: "hi" }, { onEvent: () => {} }),
    ).rejects.toThrow("Conversation not found");
  });
});
