"""FastAPI app: JSON API under /api, plus the built React UI at /.

Analyses run as background jobs (jobs.py) on the server, so a page can leave, reload or close
without losing them, and any job can be stopped.

  GET    /api/status                        Claude backend (api / claude_cli / none), models, active jobs
  GET    /api/samples                       bundled samples + whether a saved AI result exists
  GET    /api/library                       every analysed PDF: which reports exist, when
  DELETE /api/library/{doc_id}              delete a PDF's reports (+ optionally its saved AI results)
  POST   /api/jobs                          start: multipart `file` or form `sample` (+ engine/rerun/offline)
  POST   /api/docs/{doc_id}/jobs            start for an analysed PDF: switch AI/Basic, Re-run, Review with AI
  GET    /api/jobs                          all recent jobs with their latest update
  GET    /api/jobs/{id}?after=N             a job's events from index N (poll to follow progress)
  POST   /api/jobs/{id}/cancel              stop a job
  GET    /api/report/{doc_id}               a stored report
  GET    /api/docs/{doc_id}/compare         AI vs Basic: what the rules missed or grouped differently
  GET    /api/docs/{doc_id}/page/{n}.png    rendered page (the UI draws highlight boxes on top)
  GET    /api/docs/{doc_id}/meta|pdf        page sizes / original PDF
  GET    /api/docs/{doc_id}/questions       suggested questions + whether an AI answer is saved
  POST   /api/qa                            {doc_id, question, offline} → verdict + citations
  GET    /api/session                       is a login required, and is this browser logged in
  POST   /api/login | /api/logout           temporary single-user login (only if APP_USER/APP_PASSWORD set)
offline=true on any request forces the backup mode: saved AI results + Basic rules, no AI calls.
An X-Anthropic-Key header makes that request (and the job it starts) use the user's own key.
"""

from __future__ import annotations

import asyncio
import hashlib
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path

import pymupdf
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import auth, config, extractor, pipeline, qa, store
from .compare import compare
from .jobs import TERMINAL, manager
from .llm import ModelOutputError
from .pdf_reader import read_pdf

app = FastAPI(title="Policy Coverage Report")
UPLOADS = config.DATA_DIR / "uploads"
MAX_UPLOAD_MB = 20
ENGINES = {"auto", "ai", "basic"}


@dataclass(frozen=True)
class SampleInfo:
    label: str
    description: str  # what the file is
    group: str  # "policy": should produce a report | "refusal": should be refused
    purpose: str  # why it is in the demo
    expected: str  # what a reviewer should see
    source: str


SAMPLES = {
    "lemonade_renters_2.0.pdf": SampleInfo(
        "Lemonade Renters Policy 2.0", "A real renters policy written in plain English.", "policy",
        "Typical case", "A full report: covered, not covered, watch-outs and gaps.",
        "Public, GNU Free Documentation License"),
    "allstate_ap5_renters.pdf": SampleInfo(
        "Allstate AP5 Renters", "A dense 20-page traditional policy with legal wording.", "policy",
        "Hard case", "A long report with many limits and exclusions, each linked to its clause.",
        "Public sample, Nevada Division of Insurance"),
    "synthetic_renters.pdf": SampleInfo(
        "Harborline HR-1", "A fictional 3-page policy written for this demo.", "policy",
        "Accuracy check", "Every rule in the hand-written answer key (23 of 23) appears in the report.",
        "Synthetic, labelled as such inside the PDF"),
    "not_a_policy_flyer.pdf": SampleInfo(
        "Insurance flyer", "Marketing for renters insurance, not a policy.", "refusal",
        "Should be refused", "Refused by the AI policy check: it talks about insurance but has no terms.",
        "Synthetic"),
    "not_a_policy_menu.pdf": SampleInfo(
        "Diner menu", "A restaurant menu.", "refusal",
        "Should be refused", "Refused by the free keyword check, before any AI call.",
        "Synthetic"),
    "invalid_scanned.pdf": SampleInfo(
        "Scanned page", "An image-only PDF with no text layer.", "refusal",
        "Should be refused", "Refused before any AI call: there is no text to verify quotes against.",
        "Synthetic"),
}  # fmt: skip

QUESTIONS = [
    "Is my laptop covered if it's stolen from my car?",
    "My ceiling leaked from the upstairs unit and ruined my TV. Am I covered?",
    "My basement flooded after a storm. Is that covered?",
    "My roommate's bike was stolen from our apartment. Is it covered?",
    "My dog bit a neighbour. Will the policy pay for their medical bills?",
]


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _valid_key_shape(key: str) -> bool:
    return key.startswith("sk-ant-") and 20 <= len(key) <= 256 and key.isascii() and " " not in key


@app.middleware("http")
async def login_and_own_key(request: Request, call_next):
    """1) Behind the login, every /api call except PUBLIC_PATHS needs a valid session cookie.
    2) A user's own key travels in a header; it is put in a ContextVar for this request only
    (the job it starts copies that context) and is never logged, stored or echoed back."""
    if auth.needs_login(request.url.path) and not auth.valid(request.cookies.get(auth.COOKIE)):
        return JSONResponse({"detail": "Please log in."}, status_code=401)
    key = (request.headers.get(config.USER_KEY_HEADER) or "").strip()
    if key and not _valid_key_shape(key):
        return JSONResponse(
            {"detail": "That doesn't look like an Anthropic API key (it should start sk-ant-)."},
            status_code=400,
        )
    token = config.USER_API_KEY.set(key or None)
    try:
        return await call_next(request)
    finally:
        config.USER_API_KEY.reset(token)


# --- login (temporary, single user) -----------------------------------------------------


class LoginRequest(BaseModel):
    username: str
    password: str


def _secure(request: Request) -> bool:
    return request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"


@app.get("/api/session")
def session(request: Request):
    return {
        "auth_required": config.auth_enabled(),
        "logged_in": auth.valid(request.cookies.get(auth.COOKIE)),
    }


@app.post("/api/login")
async def login(req: LoginRequest, request: Request):
    if not config.auth_enabled():
        return {"logged_in": True}
    if not auth.check_password(req.username, req.password):
        await asyncio.sleep(1)  # slows down password guessing
        raise HTTPException(401, "Wrong username or password.")
    resp = JSONResponse({"logged_in": True})
    resp.set_cookie(
        auth.COOKIE, auth.new_token(), max_age=auth.SESSION_S, httponly=True,
        samesite="strict", secure=_secure(request),
    )  # fmt: skip
    return resp


@app.post("/api/logout")
def logout():
    """Refused while anything runs: a running job may be using the key being logged out."""
    if manager.active():
        raise HTTPException(
            409, "An analysis is still running. Wait for it to finish, or stop it, then log out."
        )
    resp = JSONResponse({"logged_in": False})
    resp.delete_cookie(auth.COOKIE)
    return resp


# --- status / samples / library ---------------------------------------------------------


@app.get("/api/status")
def status(offline: bool = False):
    config.FORCE_OFFLINE.set(offline)
    return {
        "backend": config.backend(),
        "live_available": config.live_mode(),
        "own_key": config.user_key() is not None,
        "own_key_allowed": config.own_key_allowed(),
        "auth_required": config.auth_enabled(),
        "public_demo": config.public_demo(),
        "active_runs": manager.active(),
        "models": {
            "policy_check": config.POLICY_CHECK.model,
            "extraction": config.EXTRACTION.model,
            "qa": config.QA.model,
        },
    }


@app.get("/api/samples")
def samples():
    """The sample library. sha256 lets the UI see that a sample is already in Your reports
    (same bytes = same report) and open that report instead of starting a new job."""
    out = []
    for name, info in SAMPLES.items():
        path = config.SAMPLES_DIR / name
        if path.exists():
            sha = _sha(path)
            out.append(
                {"name": name, **asdict(info), "sha256": sha, "pages": _pages(str(path)),
                 "saved_ai": extractor.has_saved_sha(sha)}
            )  # fmt: skip
    return out


@lru_cache(maxsize=32)
def _pages(path: str) -> int:
    with pymupdf.open(path) as d:
        return d.page_count


@app.get("/api/samples/{name}/pdf")
def sample_pdf(name: str):
    """Preview a sample before analysing it. Only the listed samples, never an arbitrary path."""
    if name not in SAMPLES or not (config.SAMPLES_DIR / name).exists():
        raise HTTPException(404, "Unknown sample")
    return FileResponse(
        config.SAMPLES_DIR / name, media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{name}"'},
    )  # fmt: skip


@app.get("/api/library")
def library():
    rows = store.library()
    shas = _sample_shas()
    for r in rows:
        r["is_sample"] = _is_sample(Path(r.pop("pdf_path")))
        r["saved_ai"] = extractor.has_saved_sha(r["sha256"])
        r["protected_ai"] = r["sha256"] in shas  # same bytes as a bundled sample
    return rows


def _is_sample(path: Path) -> bool:
    return path.resolve().parent == config.SAMPLES_DIR.resolve()


def _sample_shas() -> set[str]:
    """SHA-256 of every bundled sample. Their saved AI results are the shipped Offline backup."""
    return {_sha(p) for p in config.SAMPLES_DIR.glob("*.pdf")}


@app.delete("/api/library/{doc_id}")
def delete_doc(doc_id: str, saved_ai: bool = False):
    """Delete a PDF's reports (AI + Basic + Q&A history). An uploaded PDF file is deleted too;
    bundled samples never are. saved_ai=true also deletes its saved AI results."""
    base = doc_id.removesuffix("-basic")
    saved = store.load(base) or store.load(pipeline.basic_id(base))
    if saved is None:
        raise HTTPException(404, "Unknown document")
    sha, pdf = saved["doc"]["sha256"], Path(saved["doc"]["pdf_path"])
    if any(j["status"] not in TERMINAL and _job_sha(j["id"]) == sha for j in manager.list()):
        raise HTTPException(409, "This PDF is being analysed right now. Stop that job first.")
    store.delete([base, pipeline.basic_id(base)])
    removed = []
    if not _is_sample(pdf) and pdf.resolve().parent == UPLOADS.resolve() and pdf.exists():
        pdf.unlink()
        removed.append("uploaded PDF")
    if saved_ai and sha in _sample_shas():
        removed.append("kept the saved AI results (they belong to a bundled sample)")
    elif saved_ai:
        n = 0
        for f in config.SAVED_DIR.glob(f"{sha[:12]}_*.json"):  # results only, never live lock files
            f.unlink()
            n += 1
        removed.append(f"{n} saved AI result file(s)")
    return {"deleted": base, "also_removed": removed}


def _job_sha(job_id: str) -> str | None:
    job = manager.get(job_id)
    return job.key[0] if job else None


# --- jobs ---------------------------------------------------------------------------


async def _save_upload(file: UploadFile) -> tuple[Path, str]:
    max_mb = 5 if config.public_demo() else MAX_UPLOAD_MB
    limit = max_mb * 1024 * 1024
    data = bytearray()
    while chunk := await file.read(1024 * 1024):
        data += chunk
        if len(data) > limit:
            raise HTTPException(413, f"File is larger than {max_mb} MB")
    UPLOADS.mkdir(parents=True, exist_ok=True)
    path = UPLOADS / f"{hashlib.sha256(data).hexdigest()[:16]}.pdf"
    if not (path.exists() and path.stat().st_size == len(data)):  # same bytes: leave it alone
        tmp = path.with_suffix(".part")
        tmp.write_bytes(bytes(data))
        tmp.replace(path)  # a job reading the file never sees a half-written one
    return path, Path(file.filename or "upload.pdf").name


def _drop_orphan_upload(job) -> None:
    """A refused or failed upload never reaches the reports list, so nobody could delete it
    later. Remove such a file once its job ends (never a bundled sample, never one with a report)."""
    if job.status == "done" or job.key[0] in _sample_shas():
        return
    base = job.key[0][:12]
    if store.exists(base) or store.exists(pipeline.basic_id(base)):
        return
    for f in UPLOADS.glob("*.pdf"):
        if f.exists() and _sha(f) == job.key[0]:
            f.unlink()


def _start(
    path: Path,
    filename: str,
    label: str,
    offline: bool,
    engine: str,
    rerun: bool,
    confirm_large: bool,
):
    if engine not in ENGINES:
        raise HTTPException(400, f"engine must be one of {sorted(ENGINES)}")
    try:
        job, attached = manager.submit(
            path,
            filename,
            label,
            offline=offline,
            engine=engine,
            rerun=rerun,
            confirm_large=confirm_large,
            on_finish=_drop_orphan_upload,
        )
    except OSError:
        raise HTTPException(410, "The PDF file is gone (it may have been deleted).") from None
    return {"job_id": job.id, "attached": attached}


@app.post("/api/jobs")
async def start_job(
    file: UploadFile | None = File(None),
    sample: str | None = Form(None),
    offline: bool = Form(False),
    engine: str = Form("auto"),
    rerun: bool = Form(False),
    confirm_large: bool = Form(False),
):
    if sample:
        if sample not in SAMPLES or not (config.SAMPLES_DIR / sample).exists():
            raise HTTPException(404, "Unknown sample")
        path, filename, label = config.SAMPLES_DIR / sample, sample, SAMPLES[sample].label
    elif file is not None:
        path, filename = await _save_upload(file)
        label = filename
    else:
        raise HTTPException(400, "Send a file or pick a sample")
    return _start(path, filename, label, offline, engine, rerun, confirm_large)


class DocJobRequest(BaseModel):
    engine: str = "auto"
    rerun: bool = False
    offline: bool = False
    confirm_large: bool = False


@app.post("/api/docs/{doc_id}/jobs")
def start_doc_job(doc_id: str, req: DocJobRequest):
    """Switch an analysed PDF between AI and Basic, Re-run with AI, or Review a Basic report with AI."""
    saved = store.load(doc_id)
    if saved is None:
        raise HTTPException(404, "Unknown document")
    d = saved["doc"]
    label = d["policy_name"] or d["filename"]
    return _start(
        Path(d["pdf_path"]),
        d["filename"],
        label,
        req.offline,
        req.engine,
        req.rerun,
        req.confirm_large,
    )


@app.get("/api/jobs")
def list_jobs():
    return manager.list()


@app.get("/api/jobs/{job_id}")
def job_events(job_id: str, after: int = 0):
    got = manager.events(job_id, after)
    job = manager.get(job_id)
    if got is None or job is None:
        raise HTTPException(404, "This job is no longer available")
    events, status_ = got
    return {
        "job": job.summary(),
        "events": events,
        "next": after + len(events),
        "status": status_,
    }


@app.post("/api/jobs/{job_id}/cancel")
def cancel_job(job_id: str):
    if manager.get(job_id) is None:
        raise HTTPException(404, "Unknown job")
    return {"cancelling": manager.cancel(job_id)}


# --- reports, pages, comparison ----------------------------------------------------------


@app.get("/api/report/{doc_id}")
def report(doc_id: str):
    r = pipeline.report_for(doc_id)
    if r is None:
        raise HTTPException(404, "No report for this document")
    return r


def _doc(doc_id: str) -> dict:
    saved = store.load(doc_id)
    if saved is None:
        raise HTTPException(404, "Unknown document")
    return saved


@app.get("/api/docs/{doc_id}/compare")
def compare_reports(doc_id: str):
    base = doc_id.removesuffix("-basic")
    ai, basic = store.load(base), store.load(pipeline.basic_id(base))
    if ai is None or basic is None:
        raise HTTPException(404, "Needs both an AI report and a Basic report for this PDF")
    doc = read_pdf(ai["doc"]["pdf_path"])
    return compare(doc, ai["items"], basic["items"]) | {"ai_doc_id": base}


@lru_cache(maxsize=256)
def _render(pdf_path: str, page: int, dpi: int) -> bytes:
    with pymupdf.open(pdf_path) as d:
        return d[page - 1].get_pixmap(dpi=dpi).tobytes("png")


@app.get("/api/docs/{doc_id}/page/{n}.png")
def page_png(doc_id: str, n: int, dpi: int = 110):
    path = Path(_doc(doc_id)["doc"]["pdf_path"])
    with pymupdf.open(path) as d:
        if not 1 <= n <= d.page_count:
            raise HTTPException(404, "No such page")
    png = _render(str(path), n, min(max(dpi, 50), 200))
    return Response(png, media_type="image/png", headers={"Cache-Control": "max-age=3600"})


@app.get("/api/docs/{doc_id}/meta")
def doc_meta(doc_id: str):
    with pymupdf.open(_doc(doc_id)["doc"]["pdf_path"]) as d:
        return {
            "pages": [
                {"n": i + 1, "width": p.rect.width, "height": p.rect.height}
                for i, p in enumerate(d)
            ]
        }


@app.get("/api/docs/{doc_id}/pdf")
def doc_pdf(doc_id: str):
    return FileResponse(_doc(doc_id)["doc"]["pdf_path"], media_type="application/pdf")


# --- questions ---------------------------------------------------------------------------


@app.get("/api/docs/{doc_id}/questions")
def questions(doc_id: str):
    saved = _doc(doc_id)
    sha, items = saved["doc"]["sha256"], saved["items"]
    return [{"question": q, "saved": qa.has_saved_answer(q, items, sha)} for q in QUESTIONS]


class QARequest(BaseModel):
    doc_id: str
    question: str
    offline: bool = False


@app.post("/api/qa")
def ask(req: QARequest):
    config.FORCE_OFFLINE.set(req.offline)
    saved = _doc(req.doc_id)
    q = req.question.strip()
    if not 3 <= len(q) <= 500:
        raise HTTPException(400, "Ask a question between 3 and 500 characters")
    engine = "basic" if req.doc_id.endswith("-basic") else "ai"
    try:
        result, run = qa.answer(q, saved["items"], saved["doc"]["sha256"], engine=engine)
    except ModelOutputError as e:
        raise HTTPException(502, str(e)) from None
    except Exception as e:  # noqa: BLE001 — auth / network / CLI errors become a clear 502
        raise HTTPException(502, f"The AI answer failed: {e.__class__.__name__}: {e}") from None
    store.add_run(req.doc_id, run)
    store.save_qa(req.doc_id, result)
    return {**result.model_dump(), "run": run.model_dump()}


if config.WEB_DIST.exists():
    app.mount("/", StaticFiles(directory=config.WEB_DIST, html=True), name="web")
