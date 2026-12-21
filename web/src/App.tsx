import { useCallback, useEffect, useRef, useState } from "react";
import * as api from "./api";
import { LoginPage, LogoutButton, OwnKeyControl } from "./components/auth";
import { Home } from "./components/home";
import { ActivityButton, JobView } from "./components/jobs";
import { ReportView } from "./components/report";
import type { JobSummary, LibraryEntry, Report, Sample, Status } from "./types";

type Retry = { input?: { file?: File; sample?: string }; docId?: string; rerun?: boolean };
type View =
  | { kind: "home" }
  | { kind: "job"; jobId: string; label: string; retry: Retry }
  | { kind: "report"; report: Report; ask?: string };
type Toast = { id: string; text: string; docId?: string };

export default function App() {
  const [session, setSession] = useState<api.Session | null>(null);
  useEffect(() => {
    api.setUnauthorizedHandler(() => setSession({ auth_required: true, logged_in: false }));
    api.getSession().then(setSession).catch(() => setSession({ auth_required: false, logged_in: true }));
  }, []);
  if (session === null) return null;
  if (session.auth_required && !session.logged_in)
    return <LoginPage onLoggedIn={() => setSession({ auth_required: true, logged_in: true })} />;
  return (
    <Main
      authRequired={session.auth_required}
      onLoggedOut={() => {
        api.setOwnKey(null); // logging out removes the key from this tab
        setSession({ auth_required: true, logged_in: false });
      }}
    />
  );
}

function Main({ authRequired, onLoggedOut }: { authRequired: boolean; onLoggedOut: () => void }) {
  const [offline, setOffline] = useState(false);
  const [keyVersion, setKeyVersion] = useState(0); // bumps when the own API key is added/removed
  const [status, setStatus] = useState<Status | null>(null);
  const [samples, setSamples] = useState<Sample[]>([]);
  const [library, setLibrary] = useState<LibraryEntry[]>([]);
  const [jobs, setJobs] = useState<JobSummary[]>([]);
  const [view, setView] = useState<View>({ kind: "home" });
  const [toasts, setToasts] = useState<Toast[]>([]);
  const [pendingAsk, setPendingAsk] = useState<string | undefined>();
  const seen = useRef<Record<string, string>>({});
  const appStart = useRef(Date.now() / 1000);
  const viewRef = useRef(view);
  viewRef.current = view;

  const live = !offline && !!status?.live_available;
  const busy = jobs.some((j) => j.status === "running" || j.status === "queued");
  const hasKey = !!api.getOwnKey();

  const logout = async () => {
    try {
      await api.logout();
      onLoggedOut();
    } catch (e) {
      toast(String((e as Error).message ?? e)); // e.g. a run started in another tab
    }
  };
  const toast = (text: string, docId?: string) => setToasts((t) => [...t, { id: `${Date.now()}${Math.random()}`, text, docId }]);

  const refreshLists = useCallback(() => {
    api.getSamples().then(setSamples).catch(() => {});
    api.getLibrary().then(setLibrary).catch(() => {});
  }, []);

  useEffect(() => {
    api.getStatus(offline).then(setStatus).catch(() => setStatus(null));
  }, [offline, keyVersion]);
  useEffect(refreshLists, [refreshLists]);

  // poll the job list: fast while something runs; tell the user when a background job finishes
  useEffect(() => {
    let alive = true;
    const tick = async () => {
      try {
        const list = await api.listJobs();
        if (!alive) return;
        setJobs(list);
        let changed = false;
        for (const j of list) {
          const before = seen.current[j.id];
          const finishedUnseen = !before && j.created >= appStart.current - 1; // started and ended between two polls
          const ended = ["done", "refused", "error", "cancelled"].includes(j.status);
          if (ended && ((before && before !== j.status) || finishedUnseen)) {
            changed = true;
            const v = viewRef.current;
            if (!(v.kind === "job" && v.jobId === j.id)) {
              const text =
                j.status === "done" ? `Report ready: ${j.label}` : j.status === "cancelled" ? `Stopped: ${j.label}` : `${j.label}: ${j.message ?? j.status}`;
              toast(text, j.status === "done" ? j.doc_id ?? undefined : undefined);
            }
          }
          seen.current[j.id] = j.status;
        }
        if (changed) refreshLists();
        const active = list.some((j) => j.status === "running" || j.status === "queued");
        if (alive) setTimeout(tick, active ? 1500 : 5000);
      } catch {
        if (alive) setTimeout(tick, 5000);
      }
    };
    tick();
    return () => {
      alive = false;
    };
  }, [refreshLists]);

  const follow = (started: { job_id: string; attached: boolean }, label: string, retry: Retry) => {
    if (started.attached) toast(`Already running, showing that job: ${label}`);
    setView({ kind: "job", jobId: started.job_id, label, retry });
  };

  const run = async (input: { file?: File; sample?: string }, label: string, o: Partial<api.StartOpts> = {}) => {
    try {
      follow(await api.startJob(input, { offline, ...o }), label, { input, rerun: o.rerun });
    } catch (e) {
      toast(String((e as Error).message ?? e));
    }
  };

  const runDoc = async (docId: string, label: string, o: Partial<api.StartOpts>) => {
    try {
      follow(await api.startDocJob(docId, { offline, ...o }), label, { docId, rerun: o.rerun });
    } catch (e) {
      toast(String((e as Error).message ?? e));
    }
  };

  const openReport = async (docId: string, ask?: string) => {
    try {
      setView({ kind: "report", report: await api.getReport(docId), ask });
    } catch (e) {
      toast(`Can't open report: ${String((e as Error).message ?? e)}`);
    }
  };

  const goHome = () => {
    setView({ kind: "home" });
    refreshLists();
  };

  return (
    <div className="min-h-screen flex flex-col">
      <header className="border-b bg-white">
        <div className="mx-auto max-w-[1500px] px-6 py-3 flex items-center gap-4">
          <button onClick={goHome} className="text-left">
            <div className="font-semibold text-lg leading-tight">Policy Coverage Report</div>
            <div className="text-xs text-slate-500">What your renters policy covers, what it doesn't, and the catches. Every line backed by a verified clause.</div>
          </button>
          <button
            onClick={goHome}
            aria-current={view.kind === "home" ? "page" : undefined}
            className={`flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-medium transition ${
              view.kind === "home" ? "bg-slate-100 text-slate-900" : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
            }`}
          >
            <svg viewBox="0 0 20 20" fill="currentColor" className="h-4 w-4" aria-hidden="true">
              <path d="M10.7 2.3a1 1 0 0 0-1.4 0l-7 7A1 1 0 0 0 3 11h1v6a1 1 0 0 0 1 1h3v-4h4v4h3a1 1 0 0 0 1-1v-6h1a1 1 0 0 0 .7-1.7l-7-7Z" />
            </svg>
            Home
          </button>
          <div className="ml-auto flex items-center gap-3">
            <ActivityButton
              jobs={jobs}
              onOpen={(j) => setView({ kind: "job", jobId: j.id, label: j.label, retry: {} })}
              onOpenReport={(d) => openReport(d)}
            />
            <ModeBadge live={live} status={status} offline={offline} />
            {status?.own_key_allowed && <OwnKeyControl hasKey={hasKey} busy={busy} onChange={() => setKeyVersion((v) => v + 1)} />}
            <label className="flex items-center gap-2 text-sm select-none cursor-pointer">
              <span className={offline ? "text-slate-400" : "font-medium"}>Live</span>
              <button
                role="switch"
                aria-checked={offline}
                onClick={() => setOffline((o) => !o)}
                className={`relative h-6 w-11 rounded-full transition ${offline ? "bg-amber-500" : "bg-emerald-500"}`}
              >
                <span className={`absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition ${offline ? "left-[22px]" : "left-0.5"}`} />
              </button>
              <span className={offline ? "font-medium" : "text-slate-400"}>Offline</span>
            </label>
            {authRequired && <LogoutButton busy={busy} onLogout={logout} />}
          </div>
        </div>
      </header>

      {status?.public_demo && (
        <div className="bg-sky-50 border-b border-sky-200 text-sm text-sky-900">
          <div className="mx-auto max-w-[1500px] px-6 py-2">
            <b>Public demo.</b>{" "}
            {status.own_key
              ? "Live AI is running on your own API key. "
              : status.own_key_allowed
                ? "Live AI is off until you switch on Own API key. Without it you see the saved AI reports for the three sample policies and the no-AI Basic mode for anything you upload. "
                : "Live AI is switched off here, so you see the saved AI reports for the three sample policies and the no-AI Basic mode for anything you upload. "}
            Please don't upload private documents. The first load after a
            quiet period can take up to a minute.
          </div>
        </div>
      )}
      <main className="flex-1 mx-auto w-full max-w-[1500px] px-6 py-6">
        {view.kind === "home" && (
          <Home
            samples={samples}
            library={library}
            live={live}
            onRun={(i, label) => run(i, label)}
            onOpenReport={(d) => openReport(d)}
            onDeleted={refreshLists}
            onDuplicate={(name) => toast(`${name} is already in Your reports, so its existing report is open. Use Re-run in the report to analyse it again.`)}
          />
        )}
        {view.kind === "job" && (
          <JobView
            key={view.jobId}
            jobId={view.jobId}
            label={view.label}
            onBack={goHome}
            onDone={(r) => {
              refreshLists();
              setView({ kind: "report", report: r, ask: pendingAsk });
              setPendingAsk(undefined);
            }}
            onRetry={(o) => {
              const r = view.retry;
              const opts = { rerun: r.rerun, ...o }; // a Re-run that needed confirming is still a Re-run
              if (r.input) run(r.input, view.label, opts);
              else if (r.docId) runDoc(r.docId, view.label, opts);
              else goHome();
            }}
          />
        )}
        {view.kind === "report" && (
          <nav className="mb-4 flex items-center gap-2 text-sm" aria-label="Breadcrumb">
            <button onClick={goHome} className="rounded-lg border bg-white px-3 py-1.5 hover:bg-slate-50">← Back to home</button>
            <span className="text-slate-400">/</span>
            <span className="truncate text-slate-600">{view.report.policy_name || view.report.filename}</span>
          </nav>
        )}
        {view.kind === "report" && (
          <ReportView
            key={view.report.doc_id + view.report.analysed_at}
            report={view.report}
            offline={offline}
            live={live}
            initialQuestion={view.ask}
            onSwitch={(engine, askAfter) => {
              const r = view.report;
              const base = r.doc_id.replace(/-basic$/, "");
              const exists = engine === "ai" ? r.has_ai : r.has_basic;
              if (exists) openReport(engine === "ai" ? base : `${base}-basic`, askAfter);
              else {
                setPendingAsk(askAfter);
                runDoc(r.doc_id, r.policy_name, { engine });
              }
            }}
            onRerun={() => {
              const r = view.report;
              runDoc(r.doc_id, r.policy_name, { engine: "ai", rerun: r.has_ai || r.engine === "ai" });
            }}
          />
        )}
      </main>

      <div className="fixed bottom-4 right-4 z-40 space-y-2 w-80">
        {toasts.slice(-4).map((t) => (
          <div key={t.id} className="rounded-xl border bg-white shadow-lg p-3 text-sm flex items-start gap-2">
            <span className="flex-1">{t.text}</span>
            {t.docId && (
              <button
                onClick={() => (openReport(t.docId!), setToasts((x) => x.filter((y) => y.id !== t.id)))}
                className="rounded border px-2 py-0.5 text-xs hover:bg-slate-50"
              >
                Open
              </button>
            )}
            <button onClick={() => setToasts((x) => x.filter((y) => y.id !== t.id))} className="text-slate-400 hover:text-slate-700">✕</button>
          </div>
        ))}
      </div>
    </div>
  );
}

function ModeBadge({ live, status, offline }: { live: boolean; status: Status | null; offline: boolean }) {
  if (!status) return <span className="text-xs rounded-full bg-red-100 text-red-700 px-2.5 py-1">API server not reachable</span>;
  if (live)
    return (
      <span className="text-xs rounded-full bg-emerald-100 text-emerald-800 px-2.5 py-1">
        Live AI · {status.own_key ? "your own API key" : status.backend === "claude_cli" ? "Claude CLI (temporary local backend)" : "Claude API"}
      </span>
    );
  return (
    <span className="text-xs rounded-full bg-amber-100 text-amber-800 px-2.5 py-1">
      {offline ? "Offline backup" : "No Claude found"} · saved AI results + Basic rules (no AI)
    </span>
  );
}
