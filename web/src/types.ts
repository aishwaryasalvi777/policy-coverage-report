export type Box = { page: number; x0: number; y0: number; x1: number; y1: number };

export type ReportLine = {
  item_id: string | null;
  title: string;
  detail: string;
  amount?: string | null;
  page?: number | null;
  section?: string | null;
  quote?: string | null;
  ask_agent?: string | null;
  match_type?: string | null;
  page_corrected?: boolean;
  boxes?: Box[];
};

export type RunStat = {
  step: string;
  model: string;
  backend: string;
  cached: boolean;
  input_tokens: number;
  output_tokens: number;
  cache_read_tokens: number;
  cache_write_tokens: number;
  cost_usd: number;
  latency_ms: number;
};

export type Dropped = { item: Record<string, unknown>; reason: string };

export type Report = {
  doc_id: string;
  filename: string;
  policy_name: string;
  insurer: string | null;
  policy_type: string;
  engine: "ai" | "basic";
  source: "live" | "saved" | "basic";
  analysed_at: string;
  has_ai: boolean;
  has_basic: boolean;
  covered: ReportLine[];
  not_covered: ReportLine[];
  watch_outs: ReportLine[];
  not_mentioned: ReportLine[];
  definitions: ReportLine[];
  dropped: Dropped[];
  runs: RunStat[];
  warnings: string[];
};

export type Verdict = "covered" | "not_covered" | "partial" | "cant_determine";

export type QAResult = {
  question: string;
  verdict: Verdict;
  explanation: string;
  cited_item_ids: string[];
  ask_agent: string | null;
  guard_notes: string[];
  engine: "ai" | "basic";
  source: "live" | "saved" | "basic";
  run: RunStat;
};

export type StepEvent = { type: "step"; step: string; status: "running" | "done" | "failed"; detail: string; at?: number };
export type PipelineEvent = (
  | StepEvent
  | { type: "engine"; engine: "ai" | "basic"; reason: string }
  | { type: "note"; message: string }
  | { type: "refused"; code: string; message: string; minutes?: number }
  | { type: "error"; message: string }
  | { type: "cancelled"; message: string }
  | { type: "done"; doc_id: string; report: Report }
) & { at?: number };

export type JobStatus = "queued" | "running" | "done" | "refused" | "error" | "cancelled";
export type JobSummary = {
  id: string;
  label: string;
  status: JobStatus;
  engine: string;
  rerun: boolean;
  step: string | null;
  detail: string;
  doc_id: string | null;
  message: string | null;
  created: number;
  updated: number;
  cancel_requested: boolean;
};
export type JobEventsResponse = { job: JobSummary; events: PipelineEvent[]; next: number; status: JobStatus };

export type LibraryEntry = {
  doc_id: string;
  sha256: string;
  filename: string;
  pages: number;
  policy_name: string | null;
  updated: string;
  is_sample: boolean;
  saved_ai: boolean;
  protected_ai: boolean;
  ai: { doc_id: string; items: number; analysed_at: string } | null;
  basic: { doc_id: string; items: number; analysed_at: string } | null;
};

export type CompareLine = { item_id: string; title: string; kind: string; page: number; basic_kind?: string };
export type Compare = {
  ai_items: number;
  basic_items: number;
  agreed: number;
  missed_by_basic: CompareLine[];
  regrouped: CompareLine[];
  basic_only: number;
  basic_coverage_pct: number;
  ai_doc_id: string;
};

export type Sample = {
  name: string;
  label: string;
  description: string;
  group: "policy" | "refusal";
  purpose: string;
  expected: string;
  source: string;
  sha256: string;
  pages: number;
  saved_ai: boolean;
};
export type Status = {
  backend: "api" | "claude_cli" | "none";
  live_available: boolean;
  public_demo?: boolean;
  own_key?: boolean;
  own_key_allowed?: boolean;
  auth_required?: boolean;
  active_runs: number;
  models: Record<string, string>;
};
export type PageMeta = { n: number; width: number; height: number };
