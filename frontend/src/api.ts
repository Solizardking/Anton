// Every request goes to our own backend under /api. No key for any other service ever reaches the browser.
import { dynamicClient } from "./dynamicClient";

export interface ProverStatus {
  backend: "server" | "local" | null; ready: boolean; reachable: boolean | null;
  lean?: string; projects?: string[]; model?: string; model_ready?: boolean; busy?: boolean;
}
export interface Setup {
  prover: ProverStatus; drafting: boolean; cargo: boolean; gitleaks: boolean;
  limits: { runs_per_hour: number; bundles_per_hour: number; lean_files: number; upload_bytes: number };
}
export interface RunView { status: string; label: string; has_verdict: boolean; active: boolean }
export interface Rule { name: string; text: string }
export interface Theorem { name: string; status: "PROVED" | "UNRESOLVED"; why: string | null; axioms: string[]; type: string | null; file: string | null }
export interface Property extends Theorem { theorem: string | null }
export interface FileReport {
  file: string; open_before: string[]; open_after: string[]; note: string | null; cautions: string[]; seconds: number;
  lean: string | null; model: string | null;
}
export interface Summary { proved: number; unresolved: number; total: number; all_proved: boolean; overall: string }
export interface RunRow {
  id: string; bundle_id: string; name: string; kind: "prove" | "draft"; status: string; run: RunView; created_at: number;
  started_at?: number; finished_at?: number; error?: string; summary?: Summary; applied?: boolean;
}
export interface Run extends RunRow {
  log: { t: number; text: string }[]; rules: Rule[]; properties?: Property[]; theorems?: Theorem[]; files?: FileReport[];
  draft?: { path: string; builds: boolean | null; errors: string[]; problems: string[]; model: string };
  suggestion?: { choice: string; confidence: number; rationale: string } | null;
}
export interface Scan { clean: boolean; findings: { rule: string; file: string; line: number | null }[]; error: string | null }
export interface Approval { spec_present: boolean; hash: string; rules: Rule[]; approved: boolean; at: number | null; reason: string }
export interface Bundle {
  id: string; name: string; kind: string; files: { path: string; bytes: number }[]; lean_files: string[]; spec: string | null;
  scan: Scan | null; cargo: { ran: boolean; ok: boolean | null; log: string } | null; approval: Approval; crust: CrustProgram[];
}
export interface CrustRule { where: string; kind: string; text: string; line: number }
export interface CrustCompiler { version: string; sha256: string }
export interface CrustProgram {
  path: string; sha256: string;
  declared: { rules: CrustRule[]; compiler: CrustCompiler; repo: string; commit: string; source: string } | null;
}
export interface EvidenceRow {
  kind: "model" | "executable"; scope: string; tool: Record<string, string>; source: { path: string; sha256: string };
  artifact: { bytes: number; sha256: string } | null; assumptions: string[];
  obligations: { id: string; verdict: string; reason: string | null }[];
}
export interface Evidence {
  programs: { path: string; check: { row: EvidenceRow; repo: string; commit: string } | null }[];
  model: { rows: EvidenceRow[]; run_id: string | null; at: number | null; missing: string | null };
}
export interface CrustCatalog {
  repo: string; commit: string; compiler: CrustCompiler;
  examples: { id: string; title: string; about: string; rules: CrustRule[]; has_model: boolean }[];
}
export interface BundleRow { id: string; name: string; kind: string; created: number; approved: boolean; has_lean: boolean }
export interface Range { acu_low: number; acu_high: number; usd_low: number; usd_high: number }
export interface Estimate { stages: Record<string, Range>; total: Range }
export interface PricingInfo {
  acu_usd: number; targets: string[]; settlement: { rail: string; currency: string };
  templates: Record<string, { name: string; properties: Rule[] }>;
}
export interface Preset {
  assessment: string; findings: string[]; properties: string[];
  target: { repo: string; commit: string; lines: number; framework: string };
}

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

// The access token, never the ID token. It travels in a header, never in a URL.
export function authHeaders(): Record<string, string> {
  const token = dynamicClient.token;
  return token ? { Authorization: `Bearer ${token}` } : {};
}

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers = authHeaders();
  let payload: BodyInit | undefined;
  if (body instanceof FormData) payload = body;
  else if (body !== undefined) { payload = JSON.stringify(body); headers["content-type"] = "application/json"; }
  const r = await fetch(`/api${path}`, { method, headers, body: payload });
  let data: any = null; // eslint-disable-line @typescript-eslint/no-explicit-any
  try { data = JSON.parse(await r.text()); } catch { /* an error page from a proxy; handled below */ }
  if (!r.ok || data === null) {
    const d = data?.detail;
    throw new ApiError(r.status, typeof d === "string" ? d : Array.isArray(d) ? d.map((e) => e.msg).join("; ") : `The server had a problem (${r.status}). Try again in a minute.`);
  }
  return data as T;
}
const id = encodeURIComponent;

export const api = {
  setup: () => call<Setup>("GET", "/setup"),
  bundles: () => call<{ bundles: BundleRow[] }>("GET", "/bundles"),
  bundle: (b: string) => call<Bundle>("GET", `/bundles/${id(b)}`),
  evidence: (b: string) => call<Evidence>("GET", `/bundles/${id(b)}/evidence`),
  deleteBundle: (b: string) => call<unknown>("DELETE", `/bundles/${id(b)}`),
  vault: (p: Record<string, unknown>) => call<Bundle>("POST", "/codegen", p),
  upload: (fd: FormData) => call<Bundle>("POST", "/bundles/upload", fd),
  template: (target: string, name: string) => call<Bundle>("POST", `/templates/${target}/bundle`, { name: name || null }),
  preset: () => call<Preset>("GET", "/presets/son-of-anton"),
  usePreset: () => call<Bundle>("POST", "/presets/son-of-anton/bundle"),
  crust: () => call<CrustCatalog>("GET", "/presets/crust"),
  useCrust: (example: string) => call<Bundle>("POST", `/presets/crust/${id(example)}/bundle`),
  file: (b: string, path: string) => call<{ text: string }>("GET", `/bundles/${id(b)}/file?path=${id(path)}`),
  putSpec: (b: string, text: string) => call<Bundle>("PUT", `/bundles/${id(b)}/spec`, { text }),
  putLean: (b: string, path: string, text: string) => call<Bundle>("PUT", `/bundles/${id(b)}/lean`, { path, text }),
  draftSpec: (b: string) => call<Bundle>("POST", `/bundles/${id(b)}/draft-spec`),
  draftLean: (b: string, replace: boolean) => call<Run>("POST", `/bundles/${id(b)}/draft-lean`, { replace }),
  approve: (b: string, hash: string) => call<Bundle>("POST", `/bundles/${id(b)}/approve`, { hash }),
  start: (b: string) => call<Run>("POST", `/bundles/${id(b)}/runs`),
  runs: (b?: string) => call<{ runs: RunRow[] }>("GET", `/runs${b ? `?bundle_id=${id(b)}` : ""}`),
  run: (r: string) => call<Run>("GET", `/runs/${id(r)}`),
  cancel: (r: string) => call<Run>("POST", `/runs/${id(r)}/cancel`),
  proofs: (r: string) => call<{ proofs: Record<string, string> }>("GET", `/runs/${id(r)}/proofs`),
  report: (r: string) => call<{ markdown: string }>("GET", `/runs/${id(r)}/report`),
  pricing: () => call<PricingInfo>("GET", "/pricing"),
  estimate: (p: Record<string, unknown>) => call<Estimate>("POST", "/pricing/estimate", p),
};
