// Follows a run live. EventSource cannot send an Authorization header, so this reads the event stream with fetch. When
// the stream keeps failing it asks for the run every few seconds instead.
import { api, authHeaders, type Run } from "./api";

const MAX_FAILURES = 3;
const wait = (ms: number) => new Promise((resolve) => window.setTimeout(resolve, ms));

/** Calls onRun with every new version of the run until it is over. Returns a function that stops following. */
export function followRun(runId: string, onRun: (run: Run) => void, onError: (message: string) => void): () => void {
  const ctrl = new AbortController();
  let over = false;
  const show = (run: Run) => { if (!ctrl.signal.aborted) { onRun(run); over = !run.run.active; } };

  void (async () => {
    let failures = 0;
    while (!ctrl.signal.aborted && !over) {
      try {
        if (failures < MAX_FAILURES) {
          const r = await fetch(`/api/runs/${encodeURIComponent(runId)}/stream`, { headers: authHeaders(), signal: ctrl.signal });
          if (!r.ok || !r.body) throw new Error(String(r.status));
          await readSse(r.body, (event, data) => { if (event === "run") { failures = 0; show(JSON.parse(data) as Run); } });
          if (!over) throw new Error("the stream ended early");
        } else {
          show(await api.run(runId));
          if (!over) await wait(4000);
        }
      } catch (e) {
        if (ctrl.signal.aborted) return;
        failures += 1;
        if (failures > MAX_FAILURES + 2) { onError((e as Error).message); return; }
        await wait(1000 * failures);
      }
    }
  })();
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
