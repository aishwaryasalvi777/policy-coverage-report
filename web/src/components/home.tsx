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
};

export function Home(p: Props) {
  return (
    <div className="space-y-8">
      <Library library={p.library} onOpenReport={p.onOpenReport} onDeleted={p.onDeleted} />

      <div className="grid lg:grid-cols-[1fr_380px] gap-6">
        <Samples samples={p.samples} live={p.live} onRun={p.onRun} />
        <Upload live={p.live} onRun={p.onRun} />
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

function Samples({ samples, live, onRun }: { samples: Sample[]; live: boolean; onRun: Props["onRun"] }) {
  return (
    <section>
      <h2 className="font-semibold mb-1">Try a sample</h2>
      <p className="text-sm text-slate-500 mb-4">Two real public policies, one synthetic policy with an answer key, and three files that should be refused.</p>
      <div className="grid sm:grid-cols-2 xl:grid-cols-3 gap-3">
        {samples.map((s) => {
          const badge = s.saved_ai
            ? { text: "AI result saved", cls: "bg-emerald-50 text-emerald-700" }
            : live
              ? { text: "AI live run", cls: "bg-sky-50 text-sky-700" }
              : { text: "Basic (no AI)", cls: "bg-amber-50 text-amber-700" };
          return (
            <button key={s.name} onClick={() => onRun({ sample: s.name }, s.label)} className="text-left rounded-xl border bg-white p-4 hover:border-slate-400 hover:shadow-sm transition">
              <div className="flex items-start gap-2">
                <div className="font-medium">{s.label}</div>
                <span className={`ml-auto shrink-0 text-[10px] uppercase tracking-wide rounded px-1.5 py-0.5 ${badge.cls}`}>{badge.text}</span>
              </div>
              <div className="text-sm text-slate-500 mt-1">{s.description}</div>
            </button>
          );
        })}
      </div>
    </section>
  );
}

function Upload({ live, onRun }: { live: boolean; onRun: Props["onRun"] }) {
  const fileRef = useRef<HTMLInputElement>(null);
  const [drag, setDrag] = useState(false);
  const pick = (f?: File) => f && onRun({ file: f }, f.name);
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
