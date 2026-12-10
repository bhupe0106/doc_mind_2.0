const API_BASE = (process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8010").replace(/\/$/, "");
export const API_V1 = `${API_BASE}/api/v1`;

let accessToken: string | null = null;
let refreshInFlight: Promise<string | null> | null = null;

export function setAccessToken(token: string | null): void {
  accessToken = token;
}

export function getAccessToken(): string | null {
  return accessToken;
}

export class ApiError extends Error {
  status: number;
  code: string;
  detail: unknown;

  constructor(message: string, status: number, code = "error", detail: unknown = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.detail = detail;
  }
}

function extractDetail(payload: unknown): { message: string; code: string; detail: unknown } {
  if (typeof payload === "string" && payload.trim()) {
    return { message: payload, code: "error", detail: payload };
  }
  if (payload && typeof payload === "object") {
    const record = payload as Record<string, unknown>;
    const detail = record.detail ?? record.message ?? record.error;
    const code = typeof record.code === "string" ? record.code : "error";
    if (typeof detail === "string") {
      return { message: detail, code, detail };
    }
    if (Array.isArray(detail)) {
      const first = detail[0] as Record<string, unknown> | undefined;
      const message =
        (first && typeof first.msg === "string" && first.msg) ||
        "The request could not be validated.";
      return { message, code: "validation_error", detail };
    }
    if (detail && typeof detail === "object") {
      const nested = (detail as Record<string, unknown>).message;
      if (typeof nested === "string") {
        return { message: nested, code, detail };
      }
    }
    if (typeof record.message === "string") {
      return { message: record.message, code, detail };
    }
  }
  return { message: "Something went wrong. Please try again.", code: "error", detail: payload };
}

export async function refreshAccessToken(): Promise<string | null> {
  if (refreshInFlight) return refreshInFlight;
  const tokenAtStart = accessToken;
  refreshInFlight = (async () => {
    try {
      const response = await fetch(`${API_V1}/auth/refresh`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
      });
      if (!response.ok) {
        // Do not clobber a token that was set by a login while this was in flight.
        if (accessToken === tokenAtStart) accessToken = null;
        return null;
      }
      const data = (await response.json()) as { access_token?: string };
      accessToken = data.access_token ?? null;
      return accessToken;
    } catch {
      if (accessToken === tokenAtStart) accessToken = null;
      return null;
    } finally {
      refreshInFlight = null;
    }
  })();
  return refreshInFlight;
}

export interface ApiOptions extends Omit<RequestInit, "body"> {
  body?: unknown;
  retryOnUnauthorized?: boolean;
}

export async function api<T>(path: string, options: ApiOptions = {}): Promise<T> {
  const { body, retryOnUnauthorized = true, headers, ...rest } = options;
  const url = path.startsWith("http") ? path : `${API_V1}${path}`;

  const build = (): Promise<Response> => {
    const requestHeaders = new Headers(headers);
    if (accessToken) requestHeaders.set("Authorization", `Bearer ${accessToken}`);
    let payload: BodyInit | undefined;
    if (body instanceof FormData) {
      payload = body;
    } else if (body !== undefined) {
      requestHeaders.set("Content-Type", "application/json");
      payload = JSON.stringify(body);
    }
    return fetch(url, {
      ...rest,
      headers: requestHeaders,
      body: payload,
      credentials: "include",
    });
  };

  let response = await build();
  if (response.status === 401 && retryOnUnauthorized) {
    const refreshed = await refreshAccessToken();
    if (refreshed) {
      response = await build();
    } else if (typeof window !== "undefined") {
      window.dispatchEvent(new Event("docmind:unauthorized"));
    }
  }

  if (!response.ok) {
    let payload: unknown = null;
    try {
      payload = await response.json();
    } catch {
      try {
        payload = await response.text();
      } catch {
        payload = null;
      }
    }
    const parsed = extractDetail(payload);
    throw new ApiError(parsed.message, response.status, parsed.code, parsed.detail);
  }

  if (response.status === 204) return undefined as T;
  const contentType = response.headers.get("content-type") ?? "";
  if (contentType.includes("application/json")) {
    return (await response.json()) as T;
  }
  return (await response.text()) as unknown as T;
}

export async function apiText(path: string): Promise<string> {
  const response = await fetch(`${API_V1}${path}`, {
    headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : undefined,
    credentials: "include",
  });
  if (!response.ok) {
    throw new ApiError("The export could not be downloaded.", response.status);
  }
  return response.text();
}

export async function downloadDocument(documentId: string, filename: string): Promise<void> {
  const response = await fetch(`${API_V1}/documents/${documentId}/file`, {
    headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : undefined,
    credentials: "include",
  });
  if (!response.ok) {
    throw new ApiError("The source document could not be opened.", response.status);
  }
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2_000);
}

export async function fetchDocumentBlob(documentId: string): Promise<Blob> {
  const response = await fetch(`${API_V1}/documents/${documentId}/file`, {
    headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : undefined,
    credentials: "include",
  });
  if (!response.ok) {
    throw new ApiError("The document preview could not be loaded.", response.status);
  }
  return response.blob();
}

export interface StreamHandlers {
  onEvent: (event: string, data: Record<string, unknown>) => void;
}

export async function streamChat(
  conversationId: string,
  payload: { content: string; document_ids?: string[]; regenerate?: boolean },
  handlers: StreamHandlers,
  signal?: AbortSignal,
): Promise<void> {
  const send = (): Promise<Response> =>
    fetch(`${API_V1}/conversations/${conversationId}/messages`, {
      method: "POST",
      credentials: "include",
      signal,
      headers: {
        "Content-Type": "application/json",
        Accept: "text/event-stream",
        ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
      },
      body: JSON.stringify(payload),
    });

  let response = await send();
  if (response.status === 401) {
    const refreshed = await refreshAccessToken();
    if (refreshed) response = await send();
  }
  if (!response.ok) {
    let detail: unknown = null;
    try {
      detail = await response.json();
    } catch {
      detail = null;
    }
    const parsed = extractDetail(detail);
    throw new ApiError(parsed.message, response.status, parsed.code, parsed.detail);
  }
  if (!response.body) {
    throw new ApiError("Streaming is unavailable in this browser.", 0);
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  const dispatch = (block: string): void => {
    let eventName = "message";
    const dataLines: string[] = [];
    for (const rawLine of block.split(/\r?\n/)) {
      const line = rawLine.trimEnd();
      if (!line || line.startsWith(":")) continue;
      if (line.startsWith("event:")) {
        eventName = line.slice(6).trim();
      } else if (line.startsWith("data:")) {
        dataLines.push(line.slice(5).trimStart());
      }
    }
    if (!dataLines.length) return;
    const raw = dataLines.join("\n");
    try {
      handlers.onEvent(eventName, JSON.parse(raw) as Record<string, unknown>);
    } catch {
      handlers.onEvent(eventName, { text: raw });
    }
  };

  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let boundary = buffer.indexOf("\n\n");
      while (boundary >= 0) {
        const block = buffer.slice(0, boundary);
        buffer = buffer.slice(boundary + 2);
        dispatch(block);
        boundary = buffer.indexOf("\n\n");
      }
    }
    buffer += decoder.decode();
    if (buffer.trim()) dispatch(buffer);
  } finally {
    reader.releaseLock();
  }
}

export function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return "0 B";
  const units = ["B", "KB", "MB", "GB", "TB"];
  const exponent = Math.min(Math.floor(Math.log(bytes) / Math.log(1024)), units.length - 1);
  const value = bytes / 1024 ** exponent;
  return `${value >= 10 || exponent === 0 ? value.toFixed(0) : value.toFixed(1)} ${units[exponent]}`;
}
