"""The only place that talks to Claude.

Responsibilities:
  * offline cache — every AI result is stored as JSON in cache/, keyed by
    sha256(document) + step + model + prompt version (+ question hash for Q&A),
    so the app runs fully without credentials on the bundled samples;
  * two interchangeable backends (config.backend()):
      - "api"        Anthropic Python SDK, structured output via Pydantic, streaming, fallbacks
      - "claude_cli" the local Claude Code CLI in print mode (`claude -p --json-schema …`),
                     using the developer's Claude login — no API key needed
  * stop-reason / error checks before trusting output;
  * token + cost accounting for every call (shown in the UI's audit tab).
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable
from contextvars import ContextVar

from pydantic import BaseModel, ValidationError

from . import config
from .schemas import RunStat


class LiveModeRequired(Exception):
    """A cache miss while no Claude backend is available."""


class ModelOutputError(Exception):
    """The model refused, was cut off, or returned something unusable."""


class Cancelled(Exception):
    """The user pressed Stop. Nothing from the interrupted call is saved."""


# Set by the job runner (jobs.py) for the thread doing the work.
CANCEL: ContextVar[threading.Event | None] = ContextVar("cancel", default=None)
PROGRESS: ContextVar[Callable[[str], None] | None] = ContextVar("progress", default=None)


def check_cancel() -> None:
    ev = CANCEL.get()
    if ev is not None and ev.is_set():
        raise Cancelled("Stopped by you.")


def note(message: str) -> None:
    """Send a progress note to whoever is watching (the job's event list)."""
    cb = PROGRESS.get()
    if cb is not None:
        cb(message)


def prompt(name: str) -> str:
    return (config.PROMPTS_DIR / f"{name}.md").read_text()


def cache_key(doc_sha: str, step: config.StepModel, extra: str = "") -> str:
    raw = f"{doc_sha}|{step.prompt_version}|{step.model}|{extra}"
    return f"{doc_sha[:12]}_{step.prompt_version}_{hashlib.sha256(raw.encode()).hexdigest()[:10]}"


def cached(doc_sha: str, step: config.StepModel, extra: str = "") -> bool:
    return (config.SAVED_DIR / f"{cache_key(doc_sha, step, extra)}.json").exists()


def _cost(model: str, usage: dict) -> float:
    pin, pout, pread, pwrite = config.PRICES.get(model, (0, 0, 0, 0))
    return round(
        (
            usage.get("input_tokens", 0) * pin
            + usage.get("output_tokens", 0) * pout
            + usage.get("cache_read_tokens", 0) * pread
            + usage.get("cache_write_tokens", 0) * pwrite
        )
        / 1_000_000,
        5,
    )


def _usage(u) -> dict:
    get = (lambda k: u.get(k)) if isinstance(u, dict) else (lambda k: getattr(u, k, None))
    return {
        "input_tokens": get("input_tokens") or 0,
        "output_tokens": get("output_tokens") or 0,
        "cache_read_tokens": get("cache_read_input_tokens") or 0,
        "cache_write_tokens": get("cache_creation_input_tokens") or 0,
    }


# --- backend: Anthropic API ----------------------------------------------------------


def _call_api(step, output_model, system, content, stream, step_name):
    import anthropic

    # The user's own key (if they pasted one) is used for this call only, never stored.
    client = anthropic.Anthropic(api_key=config.user_key() or None, max_retries=3)
    kwargs: dict = {
        "model": step.model,
        "max_tokens": step.max_tokens,
        "system": system,
        "messages": [{"role": "user", "content": content}],
        "output_config": {"effort": step.effort},
    }
    if output_model is not None:
        kwargs["output_format"] = output_model
    if step.use_fallbacks:
        kwargs |= {"betas": [config.FALLBACK_BETA], "fallbacks": "default"}
    check_cancel()
    if stream or output_model is None:  # free-text answers can be long: always stream
        with client.beta.messages.stream(**kwargs) as s:
            for _ in s:  # consume events so Stop takes effect within moments (closes the stream)
                check_cancel()
            msg = s.get_final_message()
    else:
        msg = client.beta.messages.parse(**kwargs)
    check_cancel()
    if msg.stop_reason == "refusal":
        raise ModelOutputError(f"{step_name}: the model declined this request.")
    if msg.stop_reason == "max_tokens":
        raise ModelOutputError(
            f"{step_name}: output was cut off at max_tokens ({step.max_tokens})."
        )
    usage = _usage(msg.usage)
    if output_model is None:
        text = "".join(b.text for b in msg.content if b.type == "text")
        return text, usage, _cost(step.model, usage), getattr(msg, "model", None)
    if msg.parsed_output is None:
        raise ModelOutputError(f"{step_name}: no valid structured output returned.")
    return msg.parsed_output, usage, _cost(step.model, usage), getattr(msg, "model", None)


# --- backend: local Claude Code CLI ------------------------------------------------


def _call_cli(step, output_model, system, content, step_name):
    """`claude -p` with a JSON schema: no tools, no MCP, no settings, no session saved.

    Runs in a temp directory so no project CLAUDE.md is picked up; the system prompt fully
    replaces Claude Code's default one.
    """
    cli = config.claude_cli_path()
    if cli is None:
        raise LiveModeRequired("Claude CLI not found.")
    text = "\n\n".join(b["text"] for b in content if b.get("type") == "text")
    sys_text = system if isinstance(system, str) else "\n\n".join(b["text"] for b in system)
    schema_args = (
        ["--json-schema", json.dumps(output_model.model_json_schema())] if output_model else []
    )
    cmd = [
        cli, "-p",
        "--output-format", "json",
        "--model", step.model,
        "--effort", step.effort,
        *schema_args,
        "--system-prompt", sys_text,
        "--tools", "",
        "--strict-mcp-config",
        "--setting-sources", "",
        "--no-session-persistence",
    ]  # fmt: skip
    check_cancel()
    proc = subprocess.Popen(
        cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, cwd=tempfile.gettempdir(),
    )  # fmt: skip
    deadline = time.monotonic() + config.CLI_TIMEOUT_S
    pending: str | None = text  # stdin is sent on the first call only; retries must pass None
    while True:
        try:
            stdout, stderr = proc.communicate(input=pending, timeout=1.0)
            break
        except subprocess.TimeoutExpired:
            pending = None
            stopped = CANCEL.get() is not None and CANCEL.get().is_set()
            if stopped or time.monotonic() > deadline:
                proc.kill()
                proc.communicate()
                if stopped:
                    raise Cancelled("Stopped by you.") from None
                raise ModelOutputError(
                    f"{step_name}: Claude CLI timed out after {config.CLI_TIMEOUT_S}s."
                ) from None
    if proc.returncode < 0:
        raise ModelOutputError(
            f"{step_name}: the AI run was stopped before it finished (signal {-proc.returncode}). "
            "Nothing was saved; run it again."
        )
    try:
        d = json.loads(stdout)
    except json.JSONDecodeError as e:
        tail = (stderr or stdout or "").strip()[-400:] or "(no output)"
        raise ModelOutputError(
            f"{step_name}: Claude CLI exited with code {proc.returncode} and no JSON result: {tail}"
        ) from e
    if d.get("is_error") or d.get("subtype") != "success":
        raise ModelOutputError(
            f"{step_name}: Claude CLI error: {d.get('result') or d.get('subtype')}"
        )
    if output_model is None:  # plain-text mode: the answer is the "result" field
        text_out = d.get("result")
        if not isinstance(text_out, str) or not text_out.strip():
            raise ModelOutputError(f"{step_name}: Claude CLI returned an empty answer.")
        usage = _usage(d.get("usage") or {})
        return (
            text_out,
            usage,
            float(d.get("total_cost_usd") or _cost(step.model, usage)),
            step.model,
        )
    if d.get("structured_output") is None:
        raise ModelOutputError(f"{step_name}: Claude CLI returned no structured output.")
    try:
        parsed = output_model.model_validate(d["structured_output"])
    except ValidationError as e:
        raise ModelOutputError(f"{step_name}: output did not match the schema: {e}") from e
    usage = _usage(d.get("usage") or {})
    return parsed, usage, float(d.get("total_cost_usd") or _cost(step.model, usage)), step.model


# --- entry point ----------------------------------------------------------------------


def _load_cached[T: BaseModel](path, output_model: type[T]) -> tuple[T, RunStat]:
    saved = json.loads(path.read_text())
    stat = RunStat(**(saved["run"] | {"cached": True}))
    return output_model.model_validate(saved["output"]), stat


def structured_call[T: BaseModel](
    *,
    step_name: str,
    step: config.StepModel,
    output_model: type[T],
    system: str | list[dict],
    content: list[dict],
    doc_sha: str,
    extra_key: str = "",
    stream: bool = False,
    force: bool = False,
) -> tuple[T, RunStat]:
    """Return a schema-valid object: the saved result, or a fresh one from the Claude backend.

    force=True ("Re-run with AI") ignores the saved result and replaces it — unless another
    request refreshed it while this one waited for the lock, in which case that fresh result
    is reused (two people clicking Re-run cause one run, not two).
    """
    key = cache_key(doc_sha, step, extra_key)
    path = config.SAVED_DIR / f"{key}.json"
    if path.exists() and not force:
        return _load_cached(path, output_model)
    seen_mtime = path.stat().st_mtime_ns if path.exists() else None

    backend = config.backend()
    if backend == "none":
        raise LiveModeRequired(
            "No saved AI result for this file and no Claude backend is available (Offline)."
        )

    # One live call per cache key, across threads AND processes (server, CLI, scripts):
    # a duplicate request blocks here until the first one finishes, then reuses its result.
    config.SAVED_DIR.mkdir(parents=True, exist_ok=True)
    with open(config.SAVED_DIR / f"{key}.lock", "w") as lock:
        waited = False
        while True:  # poll instead of blocking, so a waiting job can still be stopped
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if not waited:
                    note("Another run is already reading this policy, waiting for it to finish")
                    waited = True
                check_cancel()
                time.sleep(0.5)
        if path.exists() and (not force or path.stat().st_mtime_ns != seen_mtime):
            return _load_cached(path, output_model)  # someone else produced it while we waited

        started = time.monotonic()
        if backend == "api":
            parsed, usage, cost, model = _call_api(
                step, output_model, system, content, stream, step_name
            )
        else:
            parsed, usage, cost, model = _call_cli(step, output_model, system, content, step_name)
        stat = RunStat(
            step=step_name,
            model=model or step.model,
            backend=backend,
            cached=False,
            cost_usd=round(cost, 5),
            latency_ms=int((time.monotonic() - started) * 1000),
            **usage,
        )
        record = {
            "key": key,
            "step": step_name,
            "prompt_version": step.prompt_version,
            "extra_key": extra_key,
            "run": stat.model_dump(),
            "output": parsed.model_dump(),
        }
        tmp = path.with_suffix(".tmp")  # write-then-rename: readers never see half a file
        tmp.write_text(json.dumps(record, indent=2, ensure_ascii=False))
        tmp.replace(path)
    return parsed, stat


def text_call(
    *, step_name: str, step: config.StepModel, system: str, user_text: str
) -> tuple[str, RunStat]:
    """A free-text Claude answer, NEVER saved or reused.

    Only for experiments that need independent fresh answers each time (the plain-chat baseline
    test, which asks the same question several times to see how much the answers vary). The
    product itself always goes through structured_call.
    """
    backend = config.backend()
    if backend == "none":
        raise LiveModeRequired("No Claude backend is available (API key or Claude CLI).")
    content = [{"type": "text", "text": user_text}]
    started = time.monotonic()
    if backend == "api":
        text, usage, cost, model = _call_api(step, None, system, content, True, step_name)
    else:
        text, usage, cost, model = _call_cli(step, None, system, content, step_name)
    stat = RunStat(
        step=step_name,
        model=model or step.model,
        backend=backend,
        cached=False,
        cost_usd=round(cost, 5),
        latency_ms=int((time.monotonic() - started) * 1000),
        **usage,
    )
    return text, stat
