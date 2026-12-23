// Every request goes to our own backend under /api. The browser never sees an Aristotle API key and
// never calls Aristotle directly.

import { dynamicClient } from "./dynamicClient";

export interface Health {
  ok: boolean; version: string; mode: "mock" | "live"; api_key_configured: boolean; cargo: boolean;
  gitleaks: boolean; halted: null | { at: number; reason: string }; default_cap_credits: number;
  max_cap_credits: number; cap_poll_seconds: number; scopes: Record<string, string>;
  agent?: string; prover_surfaces?: Record<string, string> | null;
}
export interface ProverStatus {
  backend: string | null; gateway_url: string | null; local_url: string | null; model: string;
  surfaces: Record<string, string>; key_configured: boolean | null;
}
export interface ProverFirstFile {
  file: string; holes_before: string[]; remaining: string[]; closed: string[];
  model: string | null; verdict: string | null;
}
export interface ProverFirstReport {
  content_hash: string; tried_at: number; backend: string | null; files: ProverFirstFile[];
  remaining: { file: string; lemma: string }[]; closed: { file: string; lemma: string }[];
}
export interface Metering { stage: string; target_type: string; acu_low: number; acu_high: number; usd_low: number; usd_high: number; acu_usd: number }
export interface GeneratedReport { markdown: string; generated_at: number; metering: Metering; estimate?: PricingEstimate }
export interface PricingInfo {
  agent: string; acu_usd: number; stages: string[]; targets: string[];
  settlement: { rail: string; chain: string; currency: string; metering_unit: string; acu_usd: number };
  anchors: { spec_drafting_small_project_acu: number[]; erc20_10_properties_proof_search_acu: number[] };
  templates: Record<string, { name: string; properties: string[] }>; rule: string;
}
export interface TemplateProperty { name: string; category: string; statement: string }
export interface PresetMeta {
  id: string; name: string; assessment: string; assessment_label: string;
  target: { repo: string; commit: string; file: string; lines: number; framework: string; instructions: number; state: string };
  headline: string[]; properties: string[];
  excluded_properties: { id: string; name: string; why: string }[];
  estimate_acu: { low: number; high: number; usd_low: number; usd_high: number; note: string };
  source_included: boolean;
}
export interface RunRecord {
  record_id: string; project_id?: string; bundle_id?: string; name?: string; action?: string;
  status?: string; cap_credits?: number; created_at?: number; updated_at?: number;
  recheck?: Recheck | null; report?: GeneratedReport | null;
}
export interface Balance { status: string; credits: number; small_credits: number; mock?: boolean; next_expiry_at: string | null }
export interface RunView { status: string; label: string; has_verdict: boolean; partial: boolean; running: boolean }
export interface ProjectRow {
  project_id: string; name: string | null; status: string; latest_run_status: string | null;
  created_at: string | null; last_updated: string | null; web_url: string; run: RunView;
}
export interface Property {
  name: string; status: string; kind: string; is_pass: boolean; final: boolean;
  evidence: string | null; why: string | null; source: string | null; artifacts: string[] | null;
}
export interface Question {
  question_id: string; task_id: string; content: string; suggestions: string[]; state: string;
  response: string | null; created_at: string | null;
}
export interface Task {
  task_id: string; status: string; percent_complete: number | null; description: string | null;
  output_summary: string | null; budget_failure_reason: string | null; created_at: string | null;
}
export interface CapWatch {
  project_id: string; cap_credits: number; cancel_at_cap: boolean; spent_credits: number; state: string;
  events: { t: number; msg: string }[];
}
export interface ProjectDetail {
  project: ProjectRow; tasks: Task[]; latest_task: Task | null; run: RunView; properties: Property[];
  summary: { counts: Record<string, number>; all_proved: boolean; overall: string };
  counterexamples: { name: string; status: string; evidence: string | null; why: string | null; source: string | null; artifacts: string[] }[];
  artifacts: string[]; questions: Question[]; all_questions: Question[]; cap_watch: CapWatch | null;
  recheck?: Recheck | null; billing_stop?: boolean; simulated?: boolean;
}
export interface Scan { clean: boolean; engines: string[]; findings: { rule: string; file: string; line: number | null; engine: string }[]; error: string | null }
export interface SpecApproval {
  spec_present: boolean; spec_hash: string | null; properties: string[]; approved: boolean;
  approval: { spec_hash: string; approved_at: number; approver: string; properties: string[] } | null; reason: string;
}
export interface Bundle {
  id: string; source: string; name: string; kind: string; files: { path: string; bytes: number }[];
  content_hash: string; spec: string | null; prompt: string | null; manifest: Record<string, unknown> | null;
  scan: Scan | null; cargo: { ran: boolean; ok: boolean | null; log: string } | null;
  spec_approval?: SpecApproval; prover_first?: ProverFirstReport | null;
  report?: GeneratedReport | null; preset?: PresetMeta; template_target?: string;
}
export interface PricingEstimate {
  target_chain: string; target_type: string; property_count: number; acu_usd: number;
  stages: Record<string, { acu_low: number; acu_high: number; usd_low: number; usd_high: number }>;
  total: { acu_low: number; acu_high: number; usd_low: number; usd_high: number };
  settlement: { rail: string; chain: string; currency: string };
}
export interface Recheck {
  status: string; detail: string; files: string[]; holes: Record<string, string[]>;
  kernel_check: { available: boolean; ok: boolean | null; detail: string };
  axiom_audit: { available: boolean; detail: string };
  per_property: { name: string; harmonic_status: string; recheck: string; note: string }[];
}
export interface ConfirmSummary {
  action: string; mode: string; project_name: string | null; project_id?: string; scope: string; scope_text?: string;
  cap_credits: number; cancel_at_cap: boolean; estimated_max_spend_credits: number | null; estimate_note?: string;
  balance_credits: number | null; balance_after_cap_credits: number | null; questions: boolean; prompt: string;
  files?: { path: string; bytes: number }[]; file_count?: number; kind?: string; bundle_hash?: string;
  spec_approval?: { spec_hash: string; approver: string } | null;
  property_budgets?: Record<string, { credits: number | null; acus: number | null }> | null;
  pricing_estimate?: PricingEstimate; prover_first_savings?: { closed_by_own_prover: number; acus_avoided: { acu_low: number; acu_high: number } };
}
export interface Prepared { confirmation_token: string; expires_in_seconds: number; summary: ConfirmSummary }

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const init: RequestInit = { method, headers: {} };
  // Access token (minifiedJwt) from the JS SDK. Never send the ID token.
  // See https://www.dynamic.xyz/docs/auth/tokens and dynamicClient.token.
  const token = dynamicClient.token;
  if (token) (init.headers as Record<string, string>)["Authorization"] = `Bearer ${token}`;
  if (body instanceof FormData) init.body = body;
  else if (body !== undefined) {
    init.body = JSON.stringify(body);
    (init.headers as Record<string, string>)["content-type"] = "application/json";
  }
  const r = await fetch(`/api${path}`, init);
  const text = await r.text();
  const data = text ? JSON.parse(text) : null;
  if (!r.ok) {
    const d = data?.detail;
    throw new ApiError(r.status, typeof d === "string" ? d : JSON.stringify(d ?? r.statusText));
  }
  return data as T;
}

export interface SubmitPayload {
  bundle_id: string; name: string; prompt: string | null; scope: string; cap_credits: number;
  cancel_at_cap: boolean; questions: boolean; property_budgets?: Record<string, number>;
}
export interface ContinuePayload { project_id: string; prompt: string; cap_credits: number; cancel_at_cap: boolean; questions: boolean }

export const api = {
  health: () => call<Health>("GET", "/health"),
  balance: () => call<Balance>("GET", "/balance"),
  projects: () => call<{ projects: ProjectRow[] }>("GET", "/projects"),
  project: (id: string) => call<ProjectDetail>("GET", `/projects/${encodeURIComponent(id)}`),
  fixPrompt: (id: string) => call<{ fix_prompt: string; resume_prompt: string; refuted: string[]; unresolved: string[] }>("GET", `/projects/${encodeURIComponent(id)}/fix-prompt`),
  answer: (id: string, qid: string, answer: string) =>
    call<unknown>("POST", `/projects/${encodeURIComponent(id)}/questions/${encodeURIComponent(qid)}/answer`, { answer }),
  cancel: (id: string) => call<unknown>("POST", `/projects/${encodeURIComponent(id)}/cancel`),
  codegen: (p: Record<string, unknown>) => call<Bundle>("POST", "/codegen", p),
  upload: (fd: FormData) => call<Bundle>("POST", "/bundles/upload", fd),
  bundle: (id: string) => call<Bundle>("GET", `/bundles/${id}`),
  putSpec: (id: string, text: string) => call<Bundle>("PUT", `/bundles/${id}/spec`, { text }),
  putPrompt: (id: string, text: string) => call<Bundle>("PUT", `/bundles/${id}/prompt`, { text }),
  scan: (id: string) => call<Scan>("POST", `/bundles/${id}/scan`),
  specApproval: (id: string) => call<SpecApproval>("GET", `/bundles/${id}/spec-approval`),
  approveSpec: (id: string) => call<SpecApproval>("POST", `/bundles/${id}/spec/approve`),
  pricingEstimate: (p: Record<string, unknown>) => call<{ estimate: PricingEstimate; per_property_budgets?: Record<string, { acu_low: number; acu_high: number; usd_low: number; usd_high: number }>; prover_first_savings?: { closed_by_own_prover: number; acus_avoided: { acu_low: number; acu_high: number }; net_proof_search_acu: { acu_low: number; acu_high: number }; metered_total_cap_acu: number; rule: string } }>("POST", "/pricing/estimate", p),
  prover: () => call<ProverStatus>("GET", "/prover"),
  pricing: () => call<PricingInfo>("GET", "/pricing"),
  template: (target: string) => call<{ target: string; name: string; properties: TemplateProperty[] }>("GET", `/templates/${target}`),
  templateBundle: (target: string, name?: string) => call<Bundle>("POST", `/templates/${target}/bundle`, { name: name ?? null }),
  preset: () => call<PresetMeta>("GET", "/presets/son-of-anton"),
  presetBundle: () => call<Bundle>("POST", "/presets/son-of-anton/bundle"),
  draftSpec: (id: string, targetChain?: string) => call<{ target_chain: string; template: string; spec: string; properties: string[]; approved: boolean; spec_approval: SpecApproval }>("POST", `/bundles/${id}/draft-spec`, { target_chain: targetChain ?? null }),
  proverFirst: (id: string) => call<ProverFirstReport>("POST", `/bundles/${id}/prover-first`),
  bundleReport: (id: string) => call<GeneratedReport & { bundle_id: string }>("POST", `/bundles/${id}/report`),
  projectReport: (id: string) => call<GeneratedReport & { project_id: string }>("POST", `/projects/${encodeURIComponent(id)}/report`),
  records: () => call<{ records: RunRecord[] }>("GET", "/runs/records"),
  reverify: (id: string) => call<Recheck>("POST", `/projects/${encodeURIComponent(id)}/reverify`),
  prepareSubmit: (p: SubmitPayload) => call<Prepared>("POST", "/runs/submit/prepare", p),
  submit: (p: SubmitPayload, token: string) => call<{ project_id: string; web_url: string }>("POST", "/runs/submit", { ...p, confirmation_token: token }),
  prepareContinue: (p: ContinuePayload) => call<Prepared>("POST", "/runs/continue/prepare", p),
  continueRun: (p: ContinuePayload, token: string) => call<{ project_id: string }>("POST", "/runs/continue", { ...p, confirmation_token: token }),
};

export function fmtCredits(n: number | null | undefined): string {
  return n === null || n === undefined ? "n/a" : n.toLocaleString(undefined, { maximumFractionDigits: 2 });
}
