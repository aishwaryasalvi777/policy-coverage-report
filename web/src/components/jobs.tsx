import { useEffect, useRef, useState } from "react";
import * as api from "../api";
import type { JobSummary, PipelineEvent, Report, StepEvent } from "../types";

type EngineInfo = { engine: "ai" | "basic"; reason: string } | null;

const STEP_LABEL: Record<string, string> = {
  read_pdf: "Read PDF",
  policy_check: "Is it a policy?",
  extraction: "Extract coverage",
  verify: "Verify every quote",
  store: "Save",
  report: "Build report",
};

function stepsFor(engine: "ai" | "basic" | undefined) {
  const basic = engine === "basic";
  return [
    { key: "read_pdf", label: "Read PDF", tag: "code", ai: false },
    { key: "policy_check", label: "Is it a policy?", tag: basic ? "code · keywords" : "AI · Haiku", ai: !basic },
    { key: "extraction", label: basic ? "Sort clauses" : "Extract coverage", tag: basic ? "code · rules" : "AI · Opus", ai: !basic },
    { key: "verify", label: "Verify every quote", tag: "code", ai: false },
    { key: "store", label: "Save", tag: "code", ai: false },
    { key: "report", label: "Build report", tag: "code", ai: false },
  ];
}

export function elapsed(fromSec: number, toSec = Date.now() / 1000) {
  const s = Math.max(0, Math.round(toSec - fromSec));
  return s < 60 ? `${s}s` : `${Math.floor(s / 60)}m ${String(s % 60).padStart(2, "0")}s`;
}

function Stepper({ steps, engine, note }: { steps: Record<string, StepEvent>; engine?: "ai" | "basic"; note?: string }) {
  const stopped = Object.values(steps).some((e) => e.status === "failed");
  return (
    <ol className="space-y-3">
      {stepsFor(engine).map((s) => {
        const ev = steps[s.key];
        const state: string = ev?.status ?? "pending";
        const detail = state === "running" && note ? note : ev?.detail;
        return (
          <li key={s.key} className="flex items-center gap-3">
            <span className={`h-6 w-6 shrink-0 rounded-full grid place-items-center text-xs font-bold ${state === "done" ? "bg-emerald-500 text-white" : state === "failed" ? "bg-red-500 text-white" : state === "running" ? "bg-sky-500 text-white animate-pulse" : "bg-slate-200 text-slate-500"}`}>
              {state === "done" ? "✓" : state === "failed" ? "✕" : state === "running" ? "…" : ""}
            </span>
            <span className={state === "pending" ? "text-slate-400" : state === "failed" ? "font-medium text-red-700" : ""}>{s.label}</span>
            <span className={`shrink-0 text-[10px] uppercase rounded px-1.5 py-0.5 ${s.ai ? "bg-violet-100 text-violet-700" : "bg-slate-100 text-slate-500"}`}>{s.tag}</span>
            <span className={`text-sm ${state === "failed" ? "text-red-700" : "text-slate-500"}`}>{detail ?? (stopped ? "skipped" : "")}</span>
          </li>
        );
      })}
    </ol>
  );
}

function EngineNote({ info }: { info: EngineInfo }) {
  if (!info) return null;
  const basic = info.engine === "basic";
  return (
    <div className={`mb-5 rounded-lg px-3 py-2 text-sm ${basic ? "bg-amber-50 text-amber-800" : "bg-violet-50 text-violet-800"}`}>
      <span className="font-medium">{basic ? "Basic mode (no AI)" : "AI mode"}</span> · {info.reason}
    </div>
  );
}

/** Follows one background job. Leaving this view does not affect the job. */
export function JobView(props: {
  jobId: string;
  label: string;
  onDone: (r: Report) => void;
  onBack: () => void;
  onRetry: (o: { engine?: "basic" | "ai"; confirmLarge?: boolean }) => void;
}) {
  const [events, setEvents] = useState<PipelineEvent[]>([]);
  const [job, setJob] = useState<JobSummary | null>(null);
  const [lost, setLost] = useState(false);
  const next = useRef(0);
  const finished = useRef(false);

  useEffect(() => {
    next.current = 0;
    finished.current = false;
    setEvents([]);
    let alive = true;
    const tick = async () => {
      try {
        const r = await api.jobEvents(props.jobId, next.current);
        if (!alive) return;
        next.current = r.next;
        setJob(r.job);
        if (r.events.length) setEvents((e) => [...e, ...r.events]);
        const done = r.events.find((e) => e.type === "done");
        if (done && done.type === "done" && !finished.current) {
          finished.current = true;
          props.onDone(done.report);
          return;
        }
        if (["done", "refused", "error", "cancelled"].includes(r.status)) return;
      } catch {
        if (alive) setLost(true);
        return;
      }
      if (alive) setTimeout(tick, 700);
    };
    tick();
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [props.jobId]);

  const steps: Record<string, StepEvent> = {};
  let engineInfo: EngineInfo = null;
  let note: string | undefined;
  let lastStepAt = 0;
  for (const e of events) {
    if (e.type === "step") {
      steps[e.step] = e;
      lastStepAt = e.at ?? lastStepAt;
    } else if (e.type === "engine") engineInfo = { engine: e.engine, reason: e.reason };
    else if (e.type === "note" && (e.at ?? 0) >= lastStepAt) note = e.message;
  }
  const end = [...events].reverse().find((e) => ["refused", "error", "cancelled"].includes(e.type));
  const running = !end && !lost && job?.status !== "done";
  const stopping = job?.cancel_requested && running;
  const aiReading = steps.extraction?.status === "running" && engineInfo?.engine === "ai";

  if (lost)
    return (
      <Panel tone="red" title="This job is no longer available" label={props.label}>
        <p>The server was restarted or the job was cleared from its short history. Saved reports are safe: open it from “Your reports”, or start it again.</p>
        <Actions><button onClick={props.onBack} className="btn-dark">Back to home</button></Actions>
      </Panel>
    );

  return (
    <div className="max-w-xl mx-auto mt-8 space-y-4">
      {end ? (
        <EndPanel end={end} label={props.label} onBack={props.onBack} onRetry={props.onRetry} />
      ) : (
        <div className="rounded-2xl border bg-white p-8">
          <div className="flex items-start gap-3">
            <div>
              <div className="text-sm text-slate-500">{stopping ? "Stopping…" : "Analysing in the background"}</div>
              <div className="font-semibold text-lg">{props.label}</div>
            </div>
            {job && <div className="ml-auto text-sm tabular-nums text-slate-500">{elapsed(job.created)}</div>}
          </div>
          <div className="mt-5 flex gap-2">
            <button onClick={props.onBack} className="rounded-lg border px-3 py-1.5 text-sm hover:bg-slate-50">← Back to home (keeps running)</button>
            <button
              disabled={!running || stopping}
              onClick={() => window.confirm("Stop this analysis? Unfinished AI work is not saved.") && api.cancelJob(props.jobId)}
              className="rounded-lg border border-red-300 text-red-700 px-3 py-1.5 text-sm hover:bg-red-50 disabled:opacity-40"
            >
              ■ Stop
            </button>
          </div>
        </div>
      )}
      <div className="rounded-2xl border bg-white p-6">
        <EngineNote info={engineInfo} />
        <Stepper steps={steps} engine={engineInfo?.engine} note={note} />
        {aiReading && !end && (
          <p className="text-sm text-slate-500 mt-6">
            A live AI read takes 1–2 minutes for a short policy and up to ~8 minutes for a 20-page one. You can go back to
            the home page: it keeps running, shows in Activity, and you'll be told when the report is ready.
          </p>
        )}
      </div>
    </div>
  );
}

function EndPanel({ end, label, onBack, onRetry }: { end: PipelineEvent; label: string; onBack: () => void; onRetry: (o: { engine?: "basic" | "ai"; confirmLarge?: boolean }) => void }) {
  if (end.type === "refused" && end.code === "large_document")
    return (
      <Panel tone="amber" title="This is a large document" label={label}>
        <p>{end.message}</p>
        <Actions>
          <button onClick={() => onRetry({ engine: "basic" })} className="btn-dark">Use Basic now (instant, no AI)</button>
          <button onClick={() => onRetry({ engine: "ai", confirmLarge: true })} className="rounded-lg border px-3 py-2 text-sm hover:bg-slate-50">
            Read with AI anyway (~{end.minutes} min, background)
          </button>
          <button onClick={onBack} className="rounded-lg px-3 py-2 text-sm text-slate-500 hover:bg-slate-100">Cancel</button>
        </Actions>
      </Panel>
    );
  if (end.type === "cancelled")
    return (
      <Panel tone="slate" title="Stopped" label={label}>
        <p>{end.message}</p>
        <Actions><button onClick={onBack} className="btn-dark">Back to home</button></Actions>
      </Panel>
    );
  if (end.type === "refused")
    return (
      <Panel tone="amber" title="Can't produce a report for this file" label={label}>
        <p>{end.message}</p>
        <p className="mt-3 text-xs text-slate-500">Reason code: {end.code}. Refusing is deliberate: the tool never guesses a report.</p>
        <Actions><button onClick={onBack} className="btn-dark">Back to home</button></Actions>
      </Panel>
    );
  return (
    <Panel tone="red" title="Something went wrong" label={label}>
      <p>{"message" in end ? end.message : ""}</p>
      <Actions><button onClick={onBack} className="btn-dark">Back to home</button></Actions>
    </Panel>
  );
}

function Panel({ tone, title, label, children }: { tone: "amber" | "red" | "slate"; title: string; label: string; children: React.ReactNode }) {
  const c = { amber: "border-amber-300 bg-amber-50", red: "border-red-300 bg-red-50", slate: "border-slate-300 bg-slate-50" }[tone];
  return (
    <div className={`rounded-2xl border p-8 ${c}`}>
      <div className="text-sm text-slate-500">{label}</div>
      <div className="font-semibold text-lg mb-3">{title}</div>
      {children}
    </div>
  );
}

function Actions({ children }: { children: React.ReactNode }) {
  return <div className="mt-6 flex flex-wrap gap-2">{children}</div>;
}

// ---------------------------------------------------------------- activity (header + home)

const STATUS_CHIP: Record<string, string> = {
  queued: "bg-slate-100 text-slate-600",
  running: "bg-sky-100 text-sky-800",
  done: "bg-emerald-100 text-emerald-800",
  refused: "bg-amber-100 text-amber-800",
  error: "bg-red-100 text-red-700",
  cancelled: "bg-slate-200 text-slate-600",
};

export function JobRow({ j, onOpen, onOpenReport }: { j: JobSummary; onOpen: (j: JobSummary) => void; onOpenReport: (docId: string) => void }) {
  const active = j.status === "running" || j.status === "queued";
  return (
    <li className="py-2.5 flex items-start gap-3">
      <span className={`mt-0.5 shrink-0 text-[10px] uppercase rounded px-1.5 py-0.5 ${STATUS_CHIP[j.status]}`}>
        {j.cancel_requested && active ? "stopping" : j.status}
      </span>
      <div className="min-w-0 flex-1">
        <div className="text-sm font-medium truncate">
          {j.label} <span className="text-xs font-normal text-slate-400">· {j.engine === "basic" ? "Basic" : "AI"}{j.rerun ? " re-run" : ""}</span>
        </div>
        <div className="text-xs text-slate-500 truncate">
          {active ? `${j.step ? STEP_LABEL[j.step] ?? j.step : "Waiting"}${j.detail ? `: ${j.detail}` : ""}` : j.message ?? (j.status === "done" ? "Report ready" : "")}
        </div>
      </div>
      <div className="shrink-0 flex items-center gap-1.5">
        <span className="text-xs tabular-nums text-slate-400">{elapsed(j.created, active ? undefined : j.updated)}</span>
        {j.status === "done" && j.doc_id ? (
          <button onClick={() => onOpenReport(j.doc_id!)} className="text-xs rounded border px-2 py-0.5 hover:bg-slate-50">Open</button>
        ) : (
          <button onClick={() => onOpen(j)} className="text-xs rounded border px-2 py-0.5 hover:bg-slate-50">View</button>
        )}
        {active && !j.cancel_requested && (
          <button
            onClick={() => window.confirm(`Stop “${j.label}”? Unfinished AI work is not saved.`) && api.cancelJob(j.id)}
            className="text-xs rounded border border-red-300 text-red-700 px-2 py-0.5 hover:bg-red-50"
          >
            Stop
          </button>
        )}
      </div>
    </li>
  );
}

export function ActivityButton({ jobs, onOpen, onOpenReport }: { jobs: JobSummary[]; onOpen: (j: JobSummary) => void; onOpenReport: (d: string) => void }) {
  const [open, setOpen] = useState(false);
  const running = jobs.filter((j) => j.status === "running" || j.status === "queued").length;
  return (
    <div className="relative">
      <button onClick={() => setOpen((o) => !o)} className="flex items-center gap-2 rounded-full border px-3 py-1 text-sm hover:bg-slate-50">
        {running > 0 ? <span className="h-2.5 w-2.5 rounded-full bg-sky-500 animate-pulse" /> : <span className="h-2.5 w-2.5 rounded-full bg-slate-300" />}
        Activity{running > 0 ? ` · ${running} running` : ""}
      </button>
      {open && (
        <div className="absolute right-0 mt-2 w-[440px] z-20 rounded-xl border bg-white shadow-lg p-3">
          <div className="text-xs text-slate-500 px-1 pb-1">Analyses run on the server: leave, refresh or close the page and they keep going.</div>
          {jobs.length === 0 ? (
            <p className="text-sm text-slate-500 p-2">Nothing yet.</p>
          ) : (
            <ul className="divide-y max-h-96 overflow-y-auto px-1">
              {jobs.slice(0, 15).map((j) => (
                <JobRow key={j.id} j={j} onOpen={(x) => (setOpen(false), onOpen(x))} onOpenReport={(d) => (setOpen(false), onOpenReport(d))} />
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
