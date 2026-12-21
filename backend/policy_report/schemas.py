"""Pydantic models shared by the AI steps, the database layer and the API.

The `*Output` models are what Claude must return (structured outputs). They deliberately carry
no length/range constraints — those are enforced in code (verifier, guards), where a violation
is logged instead of failing the whole call.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Kind = Literal["coverage", "exclusion", "limit", "condition", "definition"]

Topic = Literal[
    "personal_property",
    "liability",
    "medical_payments",
    "loss_of_use",
    "theft",
    "theft_from_vehicle",
    "fire_smoke",
    "water_sudden",
    "water_gradual",
    "flood",
    "earthquake",
    "sewer_backup",
    "mold",
    "wind_hail",
    "high_value_items",
    "electronics",
    "business_property",
    "roommate_property",
    "pets_dog_bite",
    "short_term_rental",
    "vehicles",
    "intentional_acts",
    "wear_and_tear",
    "pests",
    "deductible",
    "who_is_insured",
    "claims_process",
    "cancellation",
    "other",
]

Verdict = Literal["covered", "not_covered", "partial", "cant_determine"]

Engine = Literal["ai", "basic"]
# live  = AI ran just now · saved = AI result loaded from saved_ai/ · basic = rules, no AI
Source = Literal["live", "saved", "basic"]

PolicyType = Literal[
    "renters", "homeowners", "auto", "health", "life", "other_insurance", "not_a_policy"
]


# --- AI outputs -----------------------------------------------------------


class PolicyCheckOutput(BaseModel):
    is_insurance_policy: bool
    policy_type: PolicyType
    confidence: float = Field(description="0.0 to 1.0")
    reason: str


class ExtractedItem(BaseModel):
    kind: Kind
    topic: Topic
    title: str = Field(description="Short label, e.g. 'Jewelry theft limit'")
    plain_english: str = Field(description="One or two sentences a non-expert understands")
    amount: str | None = Field(description="Dollar limit copied from the quote, or null")
    deductible: str | None = Field(description="Deductible copied from the quote, or null")
    page: int = Field(description="1-based page number where the quote appears")
    section: str = Field(description="Section heading the quote sits under")
    quote: str = Field(description="Exact words copied from the policy, 8-40 words")


class ExtractionOutput(BaseModel):
    policy_name: str
    insurer: str | None
    items: list[ExtractedItem]


class QAOutput(BaseModel):
    verdict: Verdict
    explanation: str
    cited_item_ids: list[str]
    ask_agent: str | None = Field(description="Specific question to ask the agent, or null")


# --- Stored / API models --------------------------------------------------


class Box(BaseModel):
    page: int
    x0: float
    y0: float
    x1: float
    y1: float


class VerifiedItem(ExtractedItem):
    id: str
    match_type: Literal["exact", "fuzzy"]
    match_score: float
    page_corrected: bool = False
    boxes: list[Box] = []


class DroppedItem(BaseModel):
    item: dict
    reason: str


class RunStat(BaseModel):
    step: str
    model: str
    backend: str = "api"
    cached: bool
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    cost_usd: float = 0.0
    latency_ms: int = 0


class ReportLine(BaseModel):
    item_id: str | None
    title: str
    detail: str
    amount: str | None = None
    page: int | None = None
    section: str | None = None
    quote: str | None = None
    ask_agent: str | None = None
    match_type: str | None = None
    page_corrected: bool = False
    boxes: list[Box] = []


class Report(BaseModel):
    doc_id: str
    filename: str
    policy_name: str
    insurer: str | None
    policy_type: str
    engine: Engine
    source: Source
    analysed_at: str
    has_ai: bool  # an AI report exists for this PDF
    has_basic: bool  # a Basic report exists for this PDF
    covered: list[ReportLine]
    not_covered: list[ReportLine]
    watch_outs: list[ReportLine]
    not_mentioned: list[ReportLine]
    definitions: list[ReportLine]
    dropped: list[DroppedItem]
    runs: list[RunStat]
    warnings: list[str] = []


class QAResult(BaseModel):
    question: str
    verdict: Verdict
    explanation: str
    cited_item_ids: list[str]
    ask_agent: str | None
    guard_notes: list[str] = []
    engine: Engine
    source: Source
