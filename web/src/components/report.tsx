import { useEffect, useMemo, useRef, useState } from "react";
import * as api from "../api";
import type { Compare, PageMeta, QAResult, Report, ReportLine } from "../types";

const SECTIONS: { key: keyof Report; title: string; tone: string; dot: string }[] = [
  { key: "covered", title: "Covered", tone: "text-emerald-700", dot: "bg-emerald-500" },
  { key: "not_covered", title: "Not covered", tone: "text-red-700", dot: "bg-red-500" },
  { key: "watch_outs", title: "Watch-outs", tone: "text-amber-700", dot: "bg-amber-500" },
  { key: "not_mentioned", title: "Not mentioned: ask your agent", tone: "text-slate-700", dot: "bg-slate-400" },
  { key: "definitions", title: "Key definitions", tone: "text-sky-700", dot: "bg-sky-500" },
];

export function SourceBadge({ r }: { r: Report }) {
  const when = r.analysed_at ? new Date(r.analysed_at).toLocaleString() : "";
  if (r.source === "basic") return <span className="rounded-full bg-amber-100 text-amber-800 px-2.5 py-1 font-medium">Basic · no AI</span>;
  if (r.source === "live") return <span className="rounded-full bg-violet-100 text-violet-800 px-2.5 py-1 font-medium">AI · just ran</span>;
  return <span className="rounded-full bg-emerald-100 text-emerald-800 px-2.5 py-1 font-medium" title={when}>AI · saved result</span>;
}

export type ReportActions = {
  /** open this PDF's AI or Basic report (runs it as a job if needed); optional question to ask there */
  onSwitch: (e: "ai" | "basic", askAfter?: string) => void;
  /** read the policy with AI again (AI report) or for the first time (Basic report) */
  onRerun: () => void;
};

export function ReportView({ report, offline, live, initialQuestion, onSwitch, onRerun }: { report: Report; offline: boolean; live: boolean; initialQuestion?: string } & ReportActions) {
  const [tab, setTab] = useState<"report" | "audit">("report");
  const [selected, setSelected] = useState<ReportLine | null>(null);
  const byId = useMemo(() => {
    const m: Record<string, ReportLine> = {};
    for (const s of SECTIONS) for (const l of report[s.key] as ReportLine[]) if (l.item_id) m[l.item_id] = l;
    return m;
  }, [report]);
  const cost = report.runs.reduce((a, r) => a + r.cost_usd, 0);

  return (
    <div className="grid lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)] gap-6 items-start">
      <div className="space-y-4 min-w-0">
        <div className="rounded-2xl border bg-white p-5">
          <div className="flex flex-wrap items-baseline gap-x-3">
            <h1 className="text-xl font-semibold">{report.policy_name}</h1>
            {report.insurer && <span className="text-slate-500">{report.insurer}</span>}
          </div>
          <div className="mt-2 flex flex-wrap gap-2 text-xs">
            <SourceBadge r={report} />
            <Chip>{report.filename}</Chip>
            <Chip>{report.policy_type}</Chip>
            <Chip>{report.covered.length} covered · {report.not_covered.length} not covered · {report.watch_outs.length} watch-outs</Chip>
            <Chip>{report.dropped.length} dropped by the citation check</Chip>
          </div>
          {report.warnings.map((w) => (
            <p key={w} className="mt-3 text-sm rounded-lg bg-amber-50 border border-amber-200 p-3">{w}</p>
          ))}
          <div className="mt-4 flex flex-wrap items-center gap-2 text-sm">
            <div className="inline-flex rounded-lg border p-0.5">
              {(["ai", "basic"] as const).map((e) => {
                const active = report.engine === e;
                const blocked = e === "ai" && !live && !report.has_ai;
                return (
                  <button
                    key={e}
                    disabled={active || blocked}
                    title={blocked ? "No saved AI result and Claude is not available" : undefined}
                    onClick={() => onSwitch(e)}
                    className={`px-3 py-1 rounded-md ${active ? "bg-slate-900 text-white" : "hover:bg-slate-100 disabled:opacity-40 disabled:hover:bg-transparent"}`}
                  >
                    {e === "ai" ? "AI report" : "Basic (no AI)"}
                  </button>
                );
              })}
            </div>
            <button
              disabled={!live}
              title={live ? undefined : "Re-run needs Live AI"}
              onClick={() => {
                const msg = report.engine === "ai" || report.has_ai
                  ? "Re-read the whole policy with AI? This takes 1–8 minutes and replaces the saved AI result."
                  : "Review this Basic report with AI? The AI reads the whole policy (1–8 minutes, runs in the background), then shows what the rules missed.";
                if (window.confirm(msg)) onRerun();
              }}
              className="px-3 py-1.5 rounded-lg border hover:bg-slate-50 disabled:opacity-40"
            >
              {report.engine === "ai" ? "↻ Re-run with AI" : report.has_ai ? "↻ Re-run AI review" : "✨ Review with AI"}
            </button>
            {report.source === "saved" && report.analysed_at && (
              <span className="text-xs text-slate-400">saved {new Date(report.analysed_at).toLocaleString()}</span>
            )}
          </div>
          <div className="mt-3 flex gap-1 text-sm">
            {(["report", "audit"] as const).map((t) => (
              <button key={t} onClick={() => setTab(t)} className={`px-3 py-1.5 rounded-lg ${tab === t ? "bg-slate-900 text-white" : "hover:bg-slate-100"}`}>
                {t === "report" ? "Report" : `Audit trail (${report.dropped.length} dropped)`}
              </button>
            ))}
          </div>
        </div>

        {tab === "report" ? (
          <>
            {report.engine === "basic" && report.has_ai && <ReviewPanel docId={report.doc_id} onOpenAi={() => onSwitch("ai")} />}
            {report.engine === "basic" && !report.has_ai && (
              <p className="rounded-2xl border border-dashed bg-white p-4 text-sm text-slate-600">
                This report was made by rules only. {live ? "Use ✨ Review with AI above to have the AI read the policy and show what the rules missed." : "Switch to Live to have the AI review it."}
              </p>
            )}
            <QAPanel
              docId={report.doc_id}
              offline={offline}
              live={live}
              byId={byId}
              onCite={setSelected}
              initialQuestion={initialQuestion}
              engine={report.engine}
              hasAi={report.has_ai}
              onAskAi={(q) => onSwitch("ai", q)}
            />
            {SECTIONS.map((s) => {
              const lines = report[s.key] as ReportLine[];
              if (!lines.length) return null;
              return (
                <section key={s.key} className="rounded-2xl border bg-white">
                  <h2 className={`px-5 pt-4 pb-2 font-semibold flex items-center gap-2 ${s.tone}`}>
                    <span className={`h-2.5 w-2.5 rounded-full ${s.dot}`} />
                    {s.title} <span className="text-slate-400 font-normal">({lines.length})</span>
                  </h2>
                  <ul className="divide-y">
                    {lines.map((l, i) => (
                      <Line key={l.item_id ?? `${s.key}${i}`} line={l} active={selected?.item_id === l.item_id && !!l.item_id} onClick={() => l.item_id && setSelected(l)} />
                    ))}
                  </ul>
                </section>
              );
            })}
          </>
        ) : (
          <Audit report={report} cost={cost} />
        )}
      </div>

      <div className="lg:sticky lg:top-4 min-w-0">
        <PageViewer docId={report.doc_id} selected={selected} />
      </div>
    </div>
  );
}

function Chip({ children }: { children: React.ReactNode }) {
  return <span className="rounded-full bg-slate-100 text-slate-600 px-2.5 py-1">{children}</span>;
}

function Line({ line, active, onClick }: { line: ReportLine; active: boolean; onClick: () => void }) {
  const clickable = !!line.item_id;
  return (
    <li onClick={onClick} className={`px-5 py-3 ${clickable ? "cursor-pointer hover:bg-slate-50" : ""} ${active ? "bg-yellow-50" : ""}`}>
      <div className="flex items-baseline gap-2">
        <span className="font-medium">{line.title}</span>
        {line.amount && <span className="text-sm font-semibold text-slate-700">{line.amount}</span>}
        {line.page && (
          <span className="ml-auto shrink-0 text-xs text-slate-500">
            p.{line.page}
            {line.section ? ` · ${line.section}` : ""}
          </span>
        )}
      </div>
      <p className="text-sm text-slate-600 mt-0.5">{line.detail}</p>
      {line.ask_agent && <p className="text-sm mt-1"><span className="text-slate-500">Ask your agent:</span> “{line.ask_agent}”</p>}
      {active && line.quote && (
        <blockquote className="mt-2 text-sm border-l-4 border-yellow-400 pl-3 italic text-slate-700">
          “{line.quote}”
          <div className="not-italic text-xs text-slate-500 mt-1">
            Verified in the PDF ({line.match_type === "exact" ? "exact match" : "close match"}){line.page_corrected ? " · page number corrected by the checker" : ""}
          </div>
        </blockquote>
      )}
    </li>
  );
}

const VERDICT: Record<string, { label: string; cls: string }> = {
  covered: { label: "Covered", cls: "bg-emerald-100 text-emerald-800" },
  not_covered: { label: "Not covered", cls: "bg-red-100 text-red-800" },
  partial: { label: "Partly covered", cls: "bg-amber-100 text-amber-800" },
  cant_determine: { label: "Can't determine", cls: "bg-slate-200 text-slate-700" },
};

function QAPanel(props: {
  docId: string;
  offline: boolean;
  live: boolean;
  byId: Record<string, ReportLine>;
  onCite: (l: ReportLine) => void;
  initialQuestion?: string;
  engine: "ai" | "basic";
  hasAi: boolean;
  onAskAi: (q: string) => void;
}) {
  const { docId, offline, live, byId, onCite } = props;
  const [suggested, setSuggested] = useState<{ question: string; saved: boolean }[]>([]);
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<QAResult | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    api.getQuestions(docId).then(setSuggested).catch(() => setSuggested([]));
  }, [docId, result]);

  const asked = useRef(false);
  useEffect(() => {
    if (props.initialQuestion && !asked.current) {
      asked.current = true;
      submit(props.initialQuestion, false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [props.initialQuestion]);

  async function submit(question: string, forceOffline = offline) {
    if (!question.trim()) return;
    setQ(question);
    setBusy(true);
    setErr(null);
    setResult(null);
    try {
      setResult(await api.ask(docId, question, forceOffline));
    } catch (e) {
      setErr(String((e as Error).message ?? e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="rounded-2xl border bg-white p-5">
      <h2 className="font-semibold">Am I covered if…?</h2>
      <p className="text-sm text-slate-500">
        Answers use only the verified items below. If they don't settle it, the answer is “can't determine”.
        {!live && " Offline: a saved AI answer if there is one, otherwise Basic rules (no AI)."}
      </p>
      <form onSubmit={(e) => (e.preventDefault(), submit(q))} className="mt-3 flex gap-2">
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder={live ? "Describe what happened…" : "Describe what happened… (offline: saved AI answer or Basic rules)"} className="flex-1 rounded-lg border px-3 py-2 text-sm" />
        <button disabled={busy} className="rounded-lg bg-slate-900 text-white px-4 text-sm disabled:opacity-50">{busy ? "Thinking…" : "Ask"}</button>
      </form>
      <div className="mt-2 flex flex-wrap gap-2">
        {suggested.map((s) => (
          <button key={s.question} onClick={() => submit(s.question)} disabled={busy} className="text-xs rounded-full border px-2.5 py-1 hover:bg-slate-50 disabled:opacity-40">
            {s.question}
            {s.saved && <span className="ml-1 text-emerald-600">· saved</span>}
          </button>
        ))}
      </div>
      {err && <p className="mt-3 text-sm text-red-700">{err}</p>}
      {result && (
        <div className="mt-4 rounded-xl border p-4">
          <div className="flex items-center gap-2">
            <span className={`text-sm font-semibold rounded-full px-3 py-1 ${VERDICT[result.verdict].cls}`}>{VERDICT[result.verdict].label}</span>
            <span className="text-xs text-slate-400">
              {result.source === "basic" ? "Basic rules · no AI" : result.source === "saved" ? "AI · saved answer" : `AI · live · ${(result.run.latency_ms / 1000).toFixed(1)}s`}
            </span>
          </div>
          <p className="mt-2 text-sm">{result.explanation}</p>
          {result.cited_item_ids.length > 0 && (
            <div className="mt-3 space-y-1">
              <div className="text-xs text-slate-500">Based on these verified clauses (click to see them in the policy):</div>
              {result.cited_item_ids.map((id) => {
                const l = byId[id];
                return l ? (
                  <button key={id} onClick={() => onCite(l)} className="block text-left text-sm text-sky-700 hover:underline">
                    {l.title} · p.{l.page}
                  </button>
                ) : null;
              })}
            </div>
          )}
          {result.ask_agent && <p className="mt-3 text-sm"><span className="text-slate-500">Ask your agent:</span> “{result.ask_agent}”</p>}
          {result.guard_notes.map((n) => (
            <p key={n} className="mt-2 text-xs text-amber-700">Checker: {n}</p>
          ))}
          {result.source === "basic" && live && (props.engine === "ai" || props.hasAi) && (
            <button
              onClick={() => (props.engine === "ai" ? submit(result.question, false) : props.onAskAi(result.question))}
              className="mt-3 rounded-lg border px-3 py-1.5 text-sm hover:bg-slate-50"
            >
              ✨ Ask AI instead
            </button>
          )}
          {result.source === "basic" && live && props.engine === "basic" && !props.hasAi && (
            <p className="mt-3 text-xs text-slate-500">For an AI answer, use ✨ Review with AI first.</p>
          )}
        </div>
      )}
    </section>
  );
}

function Audit({ report, cost }: { report: Report; cost: number }) {
  return (
    <div className="space-y-4">
      <section className="rounded-2xl border bg-white p-5">
        <h2 className="font-semibold">Dropped by the citation check ({report.dropped.length})</h2>
        <p className="text-sm text-slate-500">The AI proposed these, but their quote (or the dollar amount) could not be found in the PDF, so they never reached the report.</p>
        {report.dropped.length === 0 && <p className="text-sm mt-3">Nothing was dropped. Every proposed item was verified.</p>}
        <ul className="mt-3 space-y-3">
          {report.dropped.map((d, i) => (
            <li key={i} className="rounded-lg bg-red-50 border border-red-100 p-3 text-sm">
              <div className="font-medium">{String(d.item.title ?? "item")} <span className="text-xs text-slate-500">(cited p.{String(d.item.page)})</span></div>
              <div className="text-red-700">{d.reason}</div>
              <div className="italic text-slate-600 mt-1">“{String(d.item.quote ?? "")}”</div>
            </li>
          ))}
        </ul>
      </section>
      <section className="rounded-2xl border bg-white p-5">
        <h2 className="font-semibold">AI runs</h2>
        {report.runs.length === 0 && <p className="text-sm mt-2">No AI was used for this report (Basic mode). Cost: $0.</p>}
        <table className="mt-3 w-full text-sm">
          <thead className="text-left text-slate-500">
            <tr><th className="py-1">Step</th><th>Model</th><th>Backend</th><th className="text-right">In</th><th className="text-right">Out</th><th className="text-right">Cost</th><th className="text-right">Time</th></tr>
          </thead>
          <tbody>
            {report.runs.map((r, i) => (
              <tr key={i} className="border-t">
                <td className="py-1.5">{r.step}</td>
                <td>{r.model}</td>
                <td>{r.backend}{r.cached ? " (cached)" : ""}</td>
                <td className="text-right">{r.input_tokens.toLocaleString()}</td>
                <td className="text-right">{r.output_tokens.toLocaleString()}</td>
                <td className="text-right">${r.cost_usd.toFixed(4)}</td>
                <td className="text-right">{(r.latency_ms / 1000).toFixed(1)}s</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="text-xs text-slate-500 mt-2">Total for the original runs: ${cost.toFixed(4)}. Cached replays cost nothing.</p>
      </section>
    </div>
  );
}

// ---------------------------------------------------------------- page viewer with highlights

function PageViewer({ docId, selected }: { docId: string; selected: ReportLine | null }) {
  const [pages, setPages] = useState<PageMeta[]>([]);
  const refs = useRef<Record<number, HTMLDivElement | null>>({});
  useEffect(() => {
    api.getMeta(docId).then((m) => setPages(m.pages)).catch(() => setPages([]));
  }, [docId]);
  useEffect(() => {
    if (selected?.page) refs.current[selected.page]?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [selected]);

  return (
    <div className="rounded-2xl border bg-slate-200/60 p-3 h-[calc(100vh-2rem)] overflow-y-auto">
      <div className="text-xs text-slate-500 px-1 pb-2">{selected ? `Showing the clause for “${selected.title}” on page ${selected.page}` : "Click any report line to see its clause highlighted in the policy."}</div>
      <div className="space-y-3">
        {pages.map((p) => (
          <div key={p.n} ref={(el) => (refs.current[p.n] = el)} className="relative bg-white shadow-sm">
            <img src={api.pageUrl(docId, p.n)} alt={`Page ${p.n}`} loading="lazy" className="w-full block" />
            {selected?.boxes
              ?.filter((b) => b.page === p.n)
              .map((b, i) => (
                <div
                  key={i}
                  className="absolute bg-yellow-300/50 mix-blend-multiply rounded-sm ring-1 ring-yellow-500/40"
                  style={{
                    left: `${(b.x0 / p.width) * 100}%`,
                    top: `${(b.y0 / p.height) * 100}%`,
                    width: `${((b.x1 - b.x0) / p.width) * 100}%`,
                    height: `${((b.y1 - b.y0) / p.height) * 100}%`,
                  }}
                />
              ))}
            <div className="absolute bottom-1 right-2 text-[10px] text-slate-400">p.{p.n}</div>
          </div>
        ))}
      </div>
    </div>
  );
}


function ReviewPanel({ docId, onOpenAi }: { docId: string; onOpenAi: () => void }) {
  const [c, setC] = useState<Compare | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    api.getCompare(docId).then(setC).catch((e) => setErr(String(e.message ?? e)));
  }, [docId]);
  if (err) return null;
  if (!c) return <div className="rounded-2xl border bg-white p-5 text-sm text-slate-500">Loading AI review…</div>;
  return (
    <section className="rounded-2xl border border-violet-200 bg-violet-50/40 p-5">
      <div className="flex items-baseline gap-2">
        <h2 className="font-semibold text-violet-900">✨ AI review of this Basic report</h2>
        <button onClick={onOpenAi} className="ml-auto text-sm text-violet-700 hover:underline">Open the AI report →</button>
      </div>
      <p className="text-sm text-slate-700 mt-1">
        The AI found <b>{c.ai_items}</b> clauses. The rules found the same clause for <b>{c.basic_coverage_pct}%</b> of them and agreed on
        the group for <b>{c.agreed}</b>. {c.basic_only > 0 && <>The rules also flagged {c.basic_only} sentence(s) the AI did not list.</>}
      </p>
      {c.missed_by_basic.length > 0 && (
        <details className="mt-3" open>
          <summary className="cursor-pointer text-sm font-medium">Missed by the rules ({c.missed_by_basic.length})</summary>
          <ul className="mt-2 space-y-1 text-sm max-h-56 overflow-y-auto">
            {c.missed_by_basic.map((m) => (
              <li key={m.item_id} className="flex gap-2"><span className="text-slate-500 w-40 shrink-0">{m.kind}</span><span>{m.title}</span><span className="ml-auto text-xs text-slate-400">p.{m.page}</span></li>
            ))}
          </ul>
        </details>
      )}
      {c.regrouped.length > 0 && (
        <details className="mt-3">
          <summary className="cursor-pointer text-sm font-medium">Put in a different group by the rules ({c.regrouped.length})</summary>
          <ul className="mt-2 space-y-1 text-sm max-h-56 overflow-y-auto">
            {c.regrouped.map((m) => (
              <li key={m.item_id} className="flex gap-2"><span>{m.title}</span><span className="ml-auto text-xs text-slate-500">AI: {m.kind} · rules: {m.basic_kind}</span></li>
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}
