"""Step 6 — SQLite storage for documents, verified items, dropped items, runs and Q&A.

The report and Q&A read only from here, never from raw model output.
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from . import config
from .schemas import DroppedItem, QAResult, RunStat, VerifiedItem

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
  doc_id TEXT PRIMARY KEY, sha256 TEXT NOT NULL, filename TEXT NOT NULL, pdf_path TEXT NOT NULL,
  pages INTEGER NOT NULL, policy_name TEXT, insurer TEXT, policy_type TEXT,
  warnings TEXT NOT NULL DEFAULT '[]', created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS items (
  doc_id TEXT NOT NULL, item_id TEXT NOT NULL, data TEXT NOT NULL,
  PRIMARY KEY (doc_id, item_id)
);
CREATE TABLE IF NOT EXISTS dropped_items (
  doc_id TEXT NOT NULL, n INTEGER NOT NULL, data TEXT NOT NULL, reason TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
  doc_id TEXT NOT NULL, data TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS qa (
  doc_id TEXT NOT NULL, question TEXT NOT NULL, data TEXT NOT NULL, created_at TEXT NOT NULL
);
"""


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


@contextmanager
def connect(db_path: Path | None = None):
    path = db_path or config.DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    try:
        yield con
        con.commit()
    finally:
        con.close()


def save_analysis(
    *,
    doc_id: str,
    sha256: str,
    filename: str,
    pdf_path: str,
    pages: int,
    policy_name: str,
    insurer: str | None,
    policy_type: str,
    items: list[VerifiedItem],
    dropped: list[DroppedItem],
    runs: list[RunStat],
    warnings: list[str],
    db_path: Path | None = None,
) -> None:
    """Replace any earlier analysis of the same document (doc_id = sha256 prefix)."""
    with connect(db_path) as con:
        for t in ("documents", "items", "dropped_items", "runs", "qa"):
            con.execute(f"DELETE FROM {t} WHERE doc_id = ?", (doc_id,))
        con.execute(
            "INSERT INTO documents VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                doc_id,
                sha256,
                filename,
                pdf_path,
                pages,
                policy_name,
                insurer,
                policy_type,
                json.dumps(warnings),
                _now(),
            ),
        )
        con.executemany(
            "INSERT INTO items VALUES (?,?,?)", [(doc_id, i.id, i.model_dump_json()) for i in items]
        )
        con.executemany(
            "INSERT INTO dropped_items VALUES (?,?,?,?)",
            [(doc_id, n, json.dumps(d.item), d.reason) for n, d in enumerate(dropped)],
        )
        con.executemany(
            "INSERT INTO runs VALUES (?,?,?)", [(doc_id, r.model_dump_json(), _now()) for r in runs]
        )


def add_run(doc_id: str, run: RunStat, db_path: Path | None = None) -> None:
    with connect(db_path) as con:
        con.execute("INSERT INTO runs VALUES (?,?,?)", (doc_id, run.model_dump_json(), _now()))


def save_qa(doc_id: str, result: QAResult, db_path: Path | None = None) -> None:
    with connect(db_path) as con:
        con.execute(
            "INSERT INTO qa VALUES (?,?,?,?)",
            (doc_id, result.question, result.model_dump_json(), _now()),
        )


def load(doc_id: str, db_path: Path | None = None) -> dict | None:
    with connect(db_path) as con:
        con.execute("BEGIN")  # one consistent snapshot across the four reads
        doc = con.execute("SELECT * FROM documents WHERE doc_id = ?", (doc_id,)).fetchone()
        if doc is None:
            return None
        items = [
            VerifiedItem.model_validate_json(r["data"])
            for r in con.execute(
                "SELECT data FROM items WHERE doc_id = ? ORDER BY rowid", (doc_id,)
            )
        ]
        dropped = [
            DroppedItem(item=json.loads(r["data"]), reason=r["reason"])
            for r in con.execute(
                "SELECT * FROM dropped_items WHERE doc_id = ? ORDER BY n", (doc_id,)
            )
        ]
        runs = [
            RunStat.model_validate_json(r["data"])
            for r in con.execute("SELECT data FROM runs WHERE doc_id = ? ORDER BY rowid", (doc_id,))
        ]
        return {
            "doc": dict(doc) | {"warnings": json.loads(doc["warnings"])},
            "items": items,
            "dropped": dropped,
            "runs": runs,
        }


def list_documents(db_path: Path | None = None) -> list[dict]:
    with connect(db_path) as con:
        return [dict(r) for r in con.execute("SELECT * FROM documents ORDER BY created_at DESC")]


def exists(doc_id: str, db_path: Path | None = None) -> bool:
    with connect(db_path) as con:
        return (
            con.execute("SELECT 1 FROM documents WHERE doc_id = ?", (doc_id,)).fetchone()
            is not None
        )


def delete(doc_ids: list[str], db_path: Path | None = None) -> None:
    with connect(db_path) as con:
        for t in ("documents", "items", "dropped_items", "runs", "qa"):
            con.executemany(f"DELETE FROM {t} WHERE doc_id = ?", [(d,) for d in doc_ids])


def library(db_path: Path | None = None) -> list[dict]:
    """One row per PDF: which reports exist (AI / Basic), item counts, last analysed."""
    with connect(db_path) as con:
        rows = con.execute(
            """SELECT d.doc_id, d.sha256, d.filename, d.pdf_path, d.pages, d.policy_name,
                      d.created_at, (SELECT COUNT(*) FROM items i WHERE i.doc_id = d.doc_id) AS n
               FROM documents d ORDER BY d.created_at DESC"""
        ).fetchall()
    out: dict[str, dict] = {}
    for r in rows:
        base = r["doc_id"].removesuffix("-basic")
        e = out.setdefault(base, {
            "doc_id": base, "sha256": r["sha256"], "filename": r["filename"],
            "pdf_path": r["pdf_path"], "pages": r["pages"], "policy_name": r["policy_name"],
            "updated": r["created_at"], "ai": None, "basic": None,
        })  # fmt: skip
        kind = "basic" if r["doc_id"].endswith("-basic") else "ai"
        e[kind] = {"doc_id": r["doc_id"], "items": r["n"], "analysed_at": r["created_at"]}
        if kind == "ai":
            e["policy_name"] = r["policy_name"]
        e["updated"] = max(e["updated"], r["created_at"])
    return sorted(out.values(), key=lambda x: x["updated"], reverse=True)
