// Live project status over Server-Sent Events, authenticated.
//
// Why not EventSource: it cannot send an Authorization header, and the
// backend requires a Bearer token on every /api route (health aside) — so
// the old EventSource stream always failed with 401 and ProjectPage
// silently degraded to polling. fetch() can send the header, so we stream
// with fetch and parse SSE frames ourselves. The Dynamic access token
// travels only in the Authorization header, exactly like every api.ts
// call — never in the URL, where it would land in logs.

import { dynamicClient } from "./dynamicClient";
import type { CapWatch, RunView, Task } from "./api";

export interface ProjectStatusEvent {
  run: RunView;
  summary: { counts: Record<string, number>; all_proved: boolean; overall: string };
  pending_questions: number;
  cap_watch: CapWatch | null;
  latest_task: Task | null;
}

export interface ProjectStreamHandlers {
  onStatus: (s: ProjectStatusEvent) => void;
  onDone: () => void;
  // Streaming gave up after retries; the caller should poll instead.
  onFallback: () => void;
}

const MAX_RETRIES = 3;

function sleep(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    const t = window.setTimeout(resolve, ms);
    signal.addEventListener("abort", () => { window.clearTimeout(t); reject(new Error("aborted")); }, { once: true });
  });
}

// Subscribes to /api/projects/{id}/stream. Returns an unsubscribe function.
// Reconnects with backoff when the stream drops; after MAX_RETRIES failed
// attempts it calls onFallback once and stops. A server "done" event ends
// the subscription cleanly via onDone.
export function subscribeProjectStream(id: string, handlers: ProjectStreamHandlers): () => void {
  const ctrl = new AbortController();
  let failures = 0;
  let finished = false;

  const run = async () => {
    while (!ctrl.signal.aborted && !finished) {
      try {
        const headers: Record<string, string> = {};
        // Read the token fresh on every attempt: a reconnect after the SDK
        // rotates the access token should use the new one.
        const token = dynamicClient.token;
        if (token) headers["Authorization"] = `Bearer ${token}`;
        const r = await fetch(`/api/projects/${encodeURIComponent(id)}/stream`, { headers, signal: ctrl.signal });
        if (!r.ok || !r.body) throw new Error(`stream failed: ${r.status}`);
        await readSse(r.body, (event, data) => {
          if (event === "status") {
            failures = 0;
            handlers.onStatus(JSON.parse(data) as ProjectStatusEvent);
          } else if (event === "done") {
            finished = true;
            handlers.onDone();
          } else if (event === "error") {
            // The backend keeps the stream open after a transient error
            // event; EventSource surfaced these via onerror, which the old
            // code treated as a stream failure. Do the same: reconnect.
            throw new Error("stream error event");
          }
        });
        if (!finished) throw new Error("stream ended");
      } catch {
        if (ctrl.signal.aborted || finished) return;
        failures += 1;
        if (failures > MAX_RETRIES) { handlers.onFallback(); return; }
        try { await sleep(Math.min(1000 * 2 ** (failures - 1), 8000), ctrl.signal); }
        catch { return; }
      }
    }
  };
  void run();
  return () => ctrl.abort();
}

async function readSse(body: ReadableStream<Uint8Array>, dispatch: (event: string, data: string) => void): Promise<void> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buf = "";
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      buf += decoder.decode(value, { stream: true });
      let frame: { text: string; rest: string } | null;
      while ((frame = takeFrame(buf)) !== null) {
        buf = frame.rest;
        const { event, data } = parseFrame(frame.text);
        if (data !== null) dispatch(event, data);
      }
    }
  } finally {
    // No-op once the stream has ended; cancels it when we bail out early
    // (e.g. a server error event) so the connection actually closes.
    reader.cancel().catch(() => undefined);
  }
}

function takeFrame(buf: string): { text: string; rest: string } | null {
  const lf = buf.indexOf("\n\n");
  const crlf = buf.indexOf("\r\n\r\n");
  if (lf === -1 && crlf === -1) return null;
  if (crlf !== -1 && (lf === -1 || crlf < lf)) return { text: buf.slice(0, crlf), rest: buf.slice(crlf + 4) };
  return { text: buf.slice(0, lf), rest: buf.slice(lf + 2) };
}

function parseFrame(frame: string): { event: string; data: string | null } {
  let event = "message";
  const dataLines: string[] = [];
  for (const line of frame.split(/\r?\n/)) {
    if (!line || line.startsWith(":")) continue; // blank or comment/heartbeat
    const colon = line.indexOf(":");
    const field = colon === -1 ? line : line.slice(0, colon);
    let value = colon === -1 ? "" : line.slice(colon + 1);
    if (value.startsWith(" ")) value = value.slice(1);
    if (field === "event") event = value;
    else if (field === "data") dataLines.push(value);
  }
  return { event, data: dataLines.length > 0 ? dataLines.join("\n") : null };
}
