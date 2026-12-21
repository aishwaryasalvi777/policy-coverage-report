"""Single source of truth for models, effort levels, thresholds and prompt versions.

Change a model or prompt here, never inline. Bumping a prompt version invalidates that
step's cached AI outputs (the version is part of the cache key).
"""

from __future__ import annotations

import os
import shutil
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SAMPLES_DIR = ROOT / "samples"
SAVED_DIR = ROOT / "saved_ai"  # saved AI results (also what Offline mode can replay)
DATA_DIR = ROOT / "data"
DB_PATH = DATA_DIR / "policy_report.db"
PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"
WEB_DIST = ROOT / "web" / "dist"


@dataclass(frozen=True)
class StepModel:
    model: str
    effort: str
    max_tokens: int
    prompt_version: str
    use_fallbacks: bool  # server-side refusal fallbacks (Opus line only)


# One model per job — see CLAUDE.md for the reasoning.
POLICY_CHECK = StepModel("claude-haiku-5-5", "low", 2_000, "policy_check.v1", False)
EXTRACTION = StepModel("claude-opus-5-5", "high", 64_000, "extract.v1", True)
# Long policies: the same model and effort, one call per page chunk, run in parallel.
# The system prompt is extract.v1 + this addendum; both versions are in the cache key.
EXTRACTION_CHUNK = StepModel("claude-opus-5-5", "high", 64_000, "extract_chunk.v1", True)
QA = StepModel("claude-opus-5-5", "medium", 8_000, "qa.v1", True)
BASELINE = StepModel("claude-opus-5-5", "medium", 16_000, "baseline.v1", True)

FALLBACK_BETA = "server-side-fallback-2026-07-01"

# USD per million tokens: (input, output, cache_read, cache_write_5m)
PRICES = {
    "claude-haiku-5-5": (0.10, 0.50, 0.01, 0.125),
    "claude-opus-5-5": (4.00, 20.00, 0.20, 5.00),
    "claude-sonnet-5-5": (2.00, 10.00, 0.10, 2.50),
}

# --- Deterministic guards -------------------------------------------------
MAX_PAGES = 80
MIN_TEXT_CHARS_PER_PAGE = 40  # below this on most pages → treat as "no text layer"
POLICY_CONFIDENCE_MIN = 0.70
POLICY_KEYWORD_MIN_HITS = 4  # distinct insurance terms needed before we spend an AI call
QUOTE_FUZZY_MIN = 90.0  # rapidfuzz score (0–100) for a non-exact quote match
QUOTE_MIN_WORDS = 4  # shorter quotes are too weak to count as evidence

# Live AI reads of documents bigger than the largest one tested need an explicit OK.
# Measured: Allstate 11,634 words → 8.4 min with Opus at high effort (~1,400 words/min).
LIVE_AI_MAX_WORDS = 12_000
LIVE_AI_WORDS_PER_MIN = 1_400

# Parallel extraction of long policies. Above CHUNK_MIN_WORDS the policy is split into page
# chunks of about CHUNK_TARGET_WORDS (1 page of overlap), at most EXTRACT_MAX_PARALLEL at once.
# Below it, the single call (and its existing saved results) is unchanged.
CHUNK_MIN_WORDS = 12_000
CHUNK_TARGET_WORDS = 8_000
EXTRACT_MAX_PARALLEL = 6
CHUNK_OVERHEAD_MIN = 1  # estimate: start-up + the slowest chunk running a little long


CLI_TIMEOUT_S = 900  # Opus extraction of a dense 20-page policy can take several minutes


# Per-request override (the UI's Live/Offline switch); the env var forces it server-wide.
FORCE_OFFLINE: ContextVar[bool] = ContextVar("force_offline", default=False)


def public_demo() -> bool:
    """A publicly hosted demo: Live AI is always off (so nobody can spend the owner's Claude
    login or key) and uploads are capped. Set POLICY_REPORT_PUBLIC=1 on the host."""
    return os.environ.get("POLICY_REPORT_PUBLIC", "0") == "1"


def offline_forced() -> bool:
    return (
        FORCE_OFFLINE.get() or public_demo() or os.environ.get("POLICY_REPORT_OFFLINE", "0") == "1"
    )


# --- Temporary single-user login + "use my own API key" ---------------------------------
# The login is on only when both env vars are set (Render secrets); locally there is none.
# The user's own key lives in their browser tab and arrives per request (X-Anthropic-Key);
# it is held in this ContextVar for that request (and the job it starts) and never written.
USER_API_KEY: ContextVar[str | None] = ContextVar("user_api_key", default=None)
USER_KEY_HEADER = "x-anthropic-key"


def auth_credentials() -> tuple[str, str] | None:
    user, pw = os.environ.get("APP_USER", ""), os.environ.get("APP_PASSWORD", "")
    return (user, pw) if user and pw else None


def auth_enabled() -> bool:
    return auth_credentials() is not None


def own_key_allowed() -> bool:
    """A public host accepts a visitor's own key only behind the login."""
    return auth_enabled() or not public_demo()


def user_key() -> str | None:
    return USER_API_KEY.get() if own_key_allowed() else None


def has_api_credentials() -> bool:
    """Best-effort check for Claude API credentials (key, token, or `ant auth login` profile)."""
    if os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        return True
    profile_dir = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "anthropic"
    return profile_dir.exists() and any(profile_dir.iterdir())


def claude_cli_path() -> str | None:
    found = os.environ.get("CLAUDE_CLI") or shutil.which("claude")
    if found:
        return found
    local = Path.home() / ".local" / "bin" / "claude"
    return str(local) if local.exists() else None


def backend() -> str:
    """Which Claude backend live calls use: "api", "claude_cli" or "none" (cached only).

    POLICY_REPORT_BACKEND=api|claude_cli forces one; otherwise an API key wins, then the CLI.
    A user's own key (sent with the request) means the API, even on the public demo.
    """
    if FORCE_OFFLINE.get() or os.environ.get("POLICY_REPORT_OFFLINE", "0") == "1":
        return "none"
    if user_key():
        return "api"
    if offline_forced():
        return "none"
    forced = os.environ.get("POLICY_REPORT_BACKEND")
    if forced == "api":
        return "api" if has_api_credentials() else "none"
    if forced == "claude_cli":
        return "claude_cli" if claude_cli_path() else "none"
    if has_api_credentials():
        return "api"
    return "claude_cli" if claude_cli_path() else "none"


def live_mode() -> bool:
    return backend() != "none"
