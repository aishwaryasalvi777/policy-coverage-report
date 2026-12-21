import { useRef, useState } from "react";
import * as api from "../api";
import type { LibraryEntry, Sample } from "../types";

type Props = {
  samples: Sample[];
  library: LibraryEntry[];
  live: boolean;
  onRun: (i: { file?: File; sample?: string }, label: string) => void;
  onOpenReport: (docId: string) => void;
  onDeleted: () => void;
  onDuplicate: (name: string) => void;
};

export function Home(p: Props) {
  return (
    <div className="space-y-8">
      <Library library={p.library} onOpenReport={p.onOpenReport} onDeleted={p.onDeleted} />

      <div className="grid lg:grid-cols-[1fr_380px] gap-6">
        <Samples samples={p.samples} library={p.library} live={p.live} onRun={p.onRun} onOpenReport={p.onOpenReport} />
        <Upload library={p.library} live={p.live} onRun={p.onRun} onOpenReport={p.onOpenReport} onDuplicate={p.onDuplicate} />
      </div>
    </div>
  );
}

function Library({ library, onOpenReport, onDeleted }: { library: LibraryEntry[]; onOpenReport: (d: string) => void; onDeleted: () => void }) {
  const [confirm, setConfirm] = useState<LibraryEntry | null>(null);
  return (
    <section className="rounded-2xl border bg-white p-5">
      <h2 className="font-semibold">Your reports ({library.length})</h2>
      <p className="text-sm text-slate-500">Every PDF analysed on this machine. Reports are kept until you delete them.</p>
      {library.length === 0 ? (
        <p className="text-sm text-slate-500 mt-3">Nothing analysed yet: pick a sample or upload a policy below.</p>
      ) : (
        <ul className="mt-3 divide-y">
          {library.map((e) => (
            <li key={e.doc_id} className="py-3 flex flex-wrap items-center gap-3">
              <div className="min-w-0 flex-1">
                <div className="font-medium truncate">{e.policy_name || e.filename}</div>
                <div className="text-xs text-slate-500 truncate">
                  {e.filename} · {e.pages} pages · {e.is_sample ? "sample" : "your upload"} · last analysed {new Date(e.updated).toLocaleString()}
                </div>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                {e.ai && (
                  <button onClick={() => onOpenReport(e.ai!.doc_id)} className="text-sm rounded-lg border px-2.5 py-1 hover:bg-slate-50">
                    <span className="text-violet-700">AI report</span> <span className="text-xs text-slate-400">{e.ai.items} items</span>
                  </button>
                )}
                {e.basic && (
                  <button onClick={() => onOpenReport(e.basic!.doc_id)} className="text-sm rounded-lg border px-2.5 py-1 hover:bg-slate-50">
                    <span className="text-amber-700">Basic report</span> <span className="text-xs text-slate-400">{e.basic.items} items</span>
                  </button>
                )}
                <button onClick={() => setConfirm(e)} className="text-sm rounded-lg border border-red-200 text-red-700 px-2.5 py-1 hover:bg-red-50">
                  Delete
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
      {confirm && <DeleteDialog entry={confirm} onClose={() => setConfirm(null)} onDeleted={() => (setConfirm(null), onDeleted())} />}
    </section>
  );
}

function DeleteDialog({ entry, onClose, onDeleted }: { entry: LibraryEntry; onClose: () => void; onDeleted: () => void }) {
  const [alsoAi, setAlsoAi] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  async function go() {
    setBusy(true);
    setErr(null);
    try {
      await api.deleteDoc(entry.doc_id, alsoAi);
      onDeleted();
    } catch (e) {
      setErr(String((e as Error).message ?? e));
      setBusy(false);
    }
  }
  return (
    <div className="fixed inset-0 z-30 grid place-items-center bg-slate-900/30 p-4" onClick={onClose}>
      <div className="w-full max-w-md rounded-2xl bg-white p-6 shadow-xl" onClick={(e) => e.stopPropagation()}>
        <h3 className="font-semibold text-lg">Delete “{entry.policy_name || entry.filename}”?</h3>
        <ul className="mt-3 text-sm text-slate-600 list-disc pl-5 space-y-1">
          <li>Its reports ({[entry.ai && "AI", entry.basic && "Basic"].filter(Boolean).join(" + ")}) and question history are deleted.</li>
          <li>{entry.is_sample ? "The sample PDF itself stays (it ships with the app)." : "Your uploaded PDF file is deleted from this machine."}</li>
        </ul>
        {entry.saved_ai && !entry.protected_ai && (
          <label className="mt-4 flex items-start gap-2 text-sm">
            <input type="checkbox" checked={alsoAi} onChange={(e) => setAlsoAi(e.target.checked)} className="mt-1" />
            <span>
              Also delete its <b>saved AI results</b>. Without them, Offline mode can only use Basic rules for this PDF, and the
              next AI read takes minutes again.
            </span>
          </label>
        )}
        {err && <p className="mt-3 text-sm text-red-700">{err}</p>}
        <div className="mt-6 flex justify-end gap-2">
          <button onClick={onClose} className="rounded-lg px-4 py-2 text-sm hover:bg-slate-100">Cancel</button>
          <button disabled={busy} onClick={go} className="rounded-lg bg-red-600 text-white px-4 py-2 text-sm disabled:opacity-50">
            {busy ? "Deleting…" : "Delete"}
          </button>
        </div>
      </div>
    </div>
  );
}

/** The report already made from these exact bytes, if any: the AI one first. */
export function existingReport(library: LibraryEntry[], sha: string): string | null {
  const e = library.find((x) => x.sha256 === sha);
  return e?.ai?.doc_id ?? e?.basic?.doc_id ?? null;
}

const PURPOSE_STYLE: Record<string, string> = {
  "Typical case": "bg-sky-50 text-sky-700 ring-sky-200",
  "Hard case": "bg-violet-50 text-violet-700 ring-violet-200",
  "Accuracy check": "bg-emerald-50 text-emerald-700 ring-emerald-200",
  "Should be refused": "bg-rose-50 text-rose-700 ring-rose-200",
};

function Samples({ samples, library, live, onRun, onOpenReport }: Pick<Props, "samples" | "library" | "live" | "onRun" | "onOpenReport">) {
  const [preview, setPreview] = useState<Sample | null>(null);
  const groups: { key: Sample["group"]; title: string; blurb: string }[] = [
    { key: "policy", title: "Sample policies", blurb: "Two real public renters policies and one synthetic policy with an answer key." },
    { key: "refusal", title: "Input checks", blurb: "Files the tool must refuse rather than guess about." },
  ];
  return (
    <section className="space-y-6">
      <div>
        <h2 className="font-semibold">Sample library</h2>
        <p className="text-sm text-slate-500">Preview any file first. Nothing runs until you choose Generate report.</p>
      </div>
      {groups.map((g) => {
        // a sample with no group (e.g. an older server) still shows, under Sample policies
        const list = samples.filter((s) => (s.group === "refusal" ? "refusal" : "policy") === g.key);
        if (!list.length) return null;
        return (
          <div key={g.key}>
            <div className="flex items-baseline gap-2 mb-2">
              <h3 className="text-sm font-semibold text-slate-700">{g.title}</h3>
              <span className="text-xs text-slate-500">{g.blurb}</span>
            </div>
            <div className="grid sm:grid-cols-2 xl:grid-cols-3 gap-3">
              {list.map((s) => (
                <SampleCard key={s.name} s={s} existing={existingReport(library, s.sha256)} live={live} onPreview={() => setPreview(s)} onRun={onRun} onOpenReport={onOpenReport} />
              ))}
            </div>
          </div>
        );
      })}
      {preview && (
        <PdfPreview
          sample={preview}
          existing={existingReport(library, preview.sha256)}
          onClose={() => setPreview(null)}
          onGenerate={() => (setPreview(null), onRun({ sample: preview.name }, preview.label))}
          onOpenReport={(d) => (setPreview(null), onOpenReport(d))}
        />
      )}
    </section>
  );
}

function SampleCard({ s, existing, live, onPreview, onRun, onOpenReport }: {
  s: Sample; existing: string | null; live: boolean; onPreview: () => void; onRun: Props["onRun"]; onOpenReport: Props["onOpenReport"];
}) {
  const engine = s.group === "refusal" ? null : s.saved_ai ? "Saved AI result" : live ? "Live AI (a few minutes)" : "Basic rules (no AI)";
  return (
    <div className="flex flex-col rounded-xl border bg-white p-4">
      <div className="flex items-start gap-2">
        <div className="min-w-0">
          <div className="font-medium leading-snug">{s.label}</div>
          <div className="text-xs text-slate-500">{s.pages} {s.pages === 1 ? "page" : "pages"} · {s.source}</div>
        </div>
        <span className={`ml-auto shrink-0 text-[10px] uppercase tracking-wide rounded px-1.5 py-0.5 ring-1 ${PURPOSE_STYLE[s.purpose] ?? "bg-slate-50 text-slate-600 ring-slate-200"}`}>
          {s.purpose}
        </span>
      </div>
      <p className="text-sm text-slate-700 mt-2">{s.description}</p>
      <p className="text-xs text-slate-500 mt-1"><span className="font-medium text-slate-600">Expected:</span> {s.expected}</p>
      <div className="mt-auto pt-3 flex items-center gap-2">
        {existing ? (
          <span className="text-xs rounded-full bg-emerald-50 text-emerald-700 px-2 py-0.5">✓ In Your reports</span>
        ) : (
          engine && <span className="text-xs text-slate-400">{engine}</span>
        )}
        <div className="ml-auto flex gap-2">
          <button onClick={onPreview} className="text-sm rounded-lg border px-2.5 py-1 hover:bg-slate-50">Preview PDF</button>
          {existing ? (
            <button onClick={() => onOpenReport(existing)} className="text-sm rounded-lg bg-slate-900 text-white px-2.5 py-1 hover:bg-slate-700">Open report</button>
          ) : (
            <button onClick={() => onRun({ sample: s.name }, s.label)} className="text-sm rounded-lg bg-slate-900 text-white px-2.5 py-1 hover:bg-slate-700">
              {s.group === "refusal" ? "Run check" : "Generate report"}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

function PdfPreview({ sample, existing, onClose, onGenerate, onOpenReport }: {
  sample: Sample; existing: string | null; onClose: () => void; onGenerate: () => void; onOpenReport: (d: string) => void;
}) {
  return (
    <div className="fixed inset-0 z-40 grid place-items-center bg-slate-900/40 p-4" onClick={onClose}>
      <div className="w-full max-w-4xl h-[85vh] flex flex-col rounded-2xl bg-white shadow-xl overflow-hidden" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center gap-3 border-b px-5 py-3">
          <div className="min-w-0">
            <div className="font-semibold truncate">{sample.label}</div>
            <div className="text-xs text-slate-500 truncate">{sample.pages} pages · {sample.source}</div>
          </div>
          <div className="ml-auto flex gap-2">
            <a href={api.samplePdfUrl(sample.name)} target="_blank" rel="noreferrer" className="text-sm rounded-lg border px-3 py-1.5 hover:bg-slate-50">Open in new tab</a>
            {existing ? (
              <button onClick={() => onOpenReport(existing)} className="text-sm rounded-lg bg-slate-900 text-white px-3 py-1.5">Open report</button>
            ) : (
              <button onClick={onGenerate} className="text-sm rounded-lg bg-slate-900 text-white px-3 py-1.5">
                {sample.group === "refusal" ? "Run check" : "Generate report"}
              </button>
            )}
            <button onClick={onClose} className="text-sm rounded-lg px-3 py-1.5 hover:bg-slate-100">Close</button>
          </div>
        </div>
        <iframe title={sample.label} src={api.samplePdfUrl(sample.name)} className="flex-1 w-full bg-slate-100" />
      </div>
    </div>
  );
}

function Upload({ library, live, onRun, onOpenReport, onDuplicate }: Pick<Props, "library" | "live" | "onRun" | "onOpenReport"> & { onDuplicate: (name: string) => void }) {
  const fileRef = useRef<HTMLInputElement>(null);
  const [drag, setDrag] = useState(false);
  const pick = async (f?: File) => {
    if (!f) return;
    const sha = await api.sha256Hex(f).catch(() => null);
    const existing = sha ? existingReport(library, sha) : null;
    if (existing) {
      onDuplicate(f.name); // same bytes as a PDF already analysed: show that report, don't redo it
      onOpenReport(existing);
    } else onRun({ file: f }, f.name);
  };
  return (
    <section>
      <h2 className="font-semibold mb-1">Or upload your own</h2>
      <p className="text-sm text-slate-500 mb-4">
        A renters policy PDF with a text layer. {live ? "Read by AI in the background (1–8 min), then saved." : "Offline: read by Basic rules (no AI), instantly."}
      </p>
      <div
        onDragOver={(e) => (e.preventDefault(), setDrag(true))}
        onDragLeave={() => setDrag(false)}
        onDrop={(e) => (e.preventDefault(), setDrag(false), pick(e.dataTransfer.files[0]))}
        onClick={() => fileRef.current?.click()}
        className={`cursor-pointer rounded-xl border-2 border-dashed p-10 text-center transition ${drag ? "border-slate-600 bg-slate-100" : "border-slate-300 bg-white hover:border-slate-400"}`}
      >
        <div className="text-3xl mb-2">📄</div>
        <div className="font-medium">Drop a PDF here</div>
        <div className="text-sm text-slate-500">or click to choose a file</div>
        <input ref={fileRef} type="file" accept="application/pdf" className="hidden" onChange={(e) => (pick(e.target.files?.[0]), (e.target.value = ""))} />
      </div>
      <p className="text-xs text-slate-400 mt-3">Files stay on this machine (data/uploads). Live AI sends the policy text to Claude; Offline sends nothing anywhere.</p>
    </section>
  );
}
