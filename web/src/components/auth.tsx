import { useState } from "react";
import * as api from "../api";

/** Temporary single-user login (shown only when the server has APP_USER / APP_PASSWORD set). */
export function LoginPage({ onLoggedIn }: { onLoggedIn: () => void }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api.login(username, password);
      onLoggedIn();
    } catch (err) {
      setError(String((err as Error).message ?? err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-slate-50 px-4">
      <form onSubmit={submit} className="w-full max-w-sm rounded-2xl border bg-white shadow-sm p-6 space-y-4">
        <div>
          <div className="font-semibold text-lg">Policy Coverage Report</div>
          <div className="text-sm text-slate-500">Log in with the username and password you were given.</div>
        </div>
        <label className="block text-sm">
          <span className="text-slate-700">Username</span>
          <input
            autoFocus
            autoComplete="username"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            className="mt-1 w-full rounded-lg border px-3 py-2"
          />
        </label>
        <label className="block text-sm">
          <span className="text-slate-700">Password</span>
          <input
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            className="mt-1 w-full rounded-lg border px-3 py-2"
          />
        </label>
        {error && <div className="text-sm text-red-700">{error}</div>}
        <button
          disabled={busy || !username || !password}
          className="w-full rounded-lg bg-slate-900 text-white py-2 text-sm font-medium disabled:opacity-50"
        >
          {busy ? "Logging in…" : "Log in"}
        </button>
      </form>
    </div>
  );
}

/** "Use my own API key": the key stays in this browser tab and goes only to this app's server,
 *  which uses it for the AI calls of that request and never saves it. */
export function OwnKeyControl({ hasKey, busy, onChange }: { hasKey: boolean; busy: boolean; onChange: () => void }) {
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState("");
  const [error, setError] = useState<string | null>(null);

  const save = () => {
    const k = draft.trim();
    if (!k.startsWith("sk-ant-")) {
      setError("An Anthropic API key starts with sk-ant-");
      return;
    }
    api.setOwnKey(k);
    setDraft("");
    setError(null);
    setOpen(false);
    onChange();
  };

  const remove = () => {
    api.setOwnKey(null);
    onChange();
  };

  return (
    <div className="relative">
      <label className="flex items-center gap-2 text-sm select-none cursor-pointer" title="Run Live AI on your own Anthropic API key">
        <span className={hasKey ? "font-medium" : "text-slate-500"}>Own API key</span>
        <button
          role="switch"
          aria-checked={hasKey}
          disabled={busy && hasKey}
          onClick={() => (hasKey ? remove() : setOpen((o) => !o))}
          title={busy && hasKey ? "A run is using your key. Wait for it to finish, or stop it." : undefined}
          className={`relative h-6 w-11 rounded-full transition disabled:opacity-50 ${hasKey ? "bg-emerald-500" : "bg-slate-300"}`}
        >
          <span className={`absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition ${hasKey ? "left-[22px]" : "left-0.5"}`} />
        </button>
      </label>
      {open && !hasKey && (
        <div className="absolute right-0 top-9 z-50 w-96 rounded-xl border bg-white shadow-lg p-4 space-y-3 text-sm">
          <div className="font-medium">Use your own Anthropic API key</div>
          <input
            type="password"
            autoFocus
            autoComplete="off"
            placeholder="sk-ant-…"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && save()}
            className="w-full rounded-lg border px-3 py-2 font-mono text-xs"
          />
          {error && <div className="text-red-700">{error}</div>}
          <ul className="text-xs text-slate-600 list-disc pl-4 space-y-1">
            <li>Kept in this browser tab only. It's removed when you close the tab, switch this off, or log out.</li>
            <li>Sent to this app's server with each AI request and used for that request only. It is never saved or logged.</li>
            <li>You pay for the runs: about $0.30–$1.20 to read a policy, a few cents per question. A key with a spending limit is safest.</li>
          </ul>
          <div className="flex justify-end gap-2">
            <button onClick={() => setOpen(false)} className="rounded border px-3 py-1">Cancel</button>
            <button onClick={save} disabled={!draft.trim()} className="rounded bg-slate-900 text-white px-3 py-1 disabled:opacity-50">
              Use this key
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

export function LogoutButton({ busy, onLogout }: { busy: boolean; onLogout: () => void }) {
  return (
    <button
      onClick={onLogout}
      disabled={busy}
      title={busy ? "An analysis is still running. Wait for it to finish, or stop it, then log out." : "Log out (also removes your API key from this tab)"}
      className="rounded-lg border px-3 py-1 text-sm hover:bg-slate-50 disabled:opacity-50 disabled:cursor-not-allowed"
    >
      Log out
    </button>
  );
}
