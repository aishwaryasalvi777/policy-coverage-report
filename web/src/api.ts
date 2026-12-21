import type { Compare, JobEventsResponse, JobSummary, LibraryEntry, PageMeta, QAResult, Report, Sample, Status } from "./types";

// --- own API key (kept in this browser tab only) + login -----------------------------------
// sessionStorage: survives a reload, gone when the tab closes or on Log out. Never sent anywhere
// but this app's own /api, in the X-Anthropic-Key header.
const KEY_STORE = "pr_own_api_key";
export const getOwnKey = () => sessionStorage.getItem(KEY_STORE);
export const setOwnKey = (k: string | null) => (k ? sessionStorage.setItem(KEY_STORE, k) : sessionStorage.removeItem(KEY_STORE));

let onUnauthorized: () => void = () => {};
export const setUnauthorizedHandler = (fn: () => void) => (onUnauthorized = fn);

function fetch(input: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers);
  const key = getOwnKey();
  if (key) headers.set("X-Anthropic-Key", key);
  return window.fetch(input, { ...init, headers, credentials: "same-origin" }).then((r) => {
    if (r.status === 401 && !input.startsWith("/api/login")) onUnauthorized();
    return r;
  });
}

async function json<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let msg = `${res.status} ${res.statusText}`;
    try {
      msg = (await res.json()).detail ?? msg;
    } catch {
      /* not json */
    }
    throw new Error(msg);
  }
  return res.json();
}

const post = (url: string, body: unknown) =>
  fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

export type Engine = "auto" | "ai" | "basic";

export const getStatus = (offline: boolean) => fetch(`/api/status?offline=${offline}`).then((r) => json<Status>(r));
export const getSamples = () => fetch("/api/samples").then((r) => json<Sample[]>(r));
export const getLibrary = () => fetch("/api/library").then((r) => json<LibraryEntry[]>(r));
export const deleteDoc = (docId: string, savedAi: boolean) =>
  fetch(`/api/library/${docId}?saved_ai=${savedAi}`, { method: "DELETE" }).then((r) =>
    json<{ deleted: string; also_removed: string[] }>(r),
  );
export const getReport = (id: string) => fetch(`/api/report/${id}`).then((r) => json<Report>(r));
export const getCompare = (id: string) => fetch(`/api/docs/${id}/compare`).then((r) => json<Compare>(r));
export const getMeta = (id: string) => fetch(`/api/docs/${id}/meta`).then((r) => json<{ pages: PageMeta[] }>(r));
export const getQuestions = (id: string) =>
  fetch(`/api/docs/${id}/questions`).then((r) => json<{ question: string; saved: boolean }[]>(r));
export const samplePdfUrl = (name: string) => `/api/samples/${encodeURIComponent(name)}/pdf`;
export const pageUrl = (id: string, n: number) => `/api/docs/${id}/page/${n}.png?dpi=110`;

export const ask = (doc_id: string, question: string, offline: boolean) =>
  post("/api/qa", { doc_id, question, offline }).then((r) => json<QAResult>(r));

// --- background jobs -------------------------------------------------------------------
export type StartOpts = { offline: boolean; engine?: Engine; rerun?: boolean; confirmLarge?: boolean };
type Started = { job_id: string; attached: boolean };

export function startJob(input: { file?: File; sample?: string }, o: StartOpts) {
  const form = new FormData();
  if (input.file) form.append("file", input.file);
  if (input.sample) form.append("sample", input.sample);
  form.append("offline", String(o.offline));
  form.append("engine", o.engine ?? "auto");
  form.append("rerun", String(!!o.rerun));
  form.append("confirm_large", String(!!o.confirmLarge));
  return fetch("/api/jobs", { method: "POST", body: form }).then((r) => json<Started>(r));
}

export const startDocJob = (docId: string, o: StartOpts) =>
  post(`/api/docs/${docId}/jobs`, {
    engine: o.engine ?? "auto",
    rerun: !!o.rerun,
    offline: o.offline,
    confirm_large: !!o.confirmLarge,
  }).then((r) => json<Started>(r));

export const listJobs = () => fetch("/api/jobs").then((r) => json<JobSummary[]>(r));
export const jobEvents = (id: string, after: number) =>
  fetch(`/api/jobs/${id}?after=${after}`).then((r) => json<JobEventsResponse>(r));
export const cancelJob = (id: string) => post(`/api/jobs/${id}/cancel`, {}).then((r) => json<{ cancelling: boolean }>(r));

// --- session ---------------------------------------------------------------------------
export type Session = { auth_required: boolean; logged_in: boolean };
export const getSession = () => fetch("/api/session").then((r) => json<Session>(r));
export const login = (username: string, password: string) =>
  post("/api/login", { username, password }).then((r) => json<{ logged_in: boolean }>(r));
export const logout = () => post("/api/logout", {}).then((r) => json<{ logged_in: boolean }>(r));

/** SHA-256 of a file, in the browser: lets the UI spot a PDF that is already in Your reports. */
export async function sha256Hex(file: File): Promise<string | null> {
  if (!window.crypto?.subtle) return null; // not a secure context: just upload it
  const digest = await crypto.subtle.digest("SHA-256", await file.arrayBuffer());
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, "0")).join("");
}
