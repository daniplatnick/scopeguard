"""Local SQLite persistence for ScopeGuard projects and change orders."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS projects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    client_name TEXT NOT NULL,
    hourly_rate_usd REAL NOT NULL DEFAULT 100.0,
    original_fee_usd REAL NOT NULL DEFAULT 2500.0,
    included_revisions INTEGER NOT NULL DEFAULT 2,
    deliverables_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS change_orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL,
    project_id INTEGER NOT NULL,
    request_summary TEXT NOT NULL,
    raw_client_message TEXT NOT NULL,
    classification TEXT NOT NULL,
    estimated_hours REAL NOT NULL DEFAULT 0.0,
    additional_fee_usd REAL NOT NULL DEFAULT 0.0,
    timeline_days_added INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'DRAFT',
    diplomatic_reply TEXT NOT NULL DEFAULT '',
    document_markdown TEXT NOT NULL DEFAULT '',
    document_html TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
);
"""


class ScopeGuardStore:
    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as conn:
            conn.executescript(SCHEMA)

    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def create_project(
        self,
        name: str,
        client_name: str,
        hourly_rate_usd: float,
        original_fee_usd: float,
        included_revisions: int,
        deliverables: list[str],
    ) -> int:
        clean_delivs = [d.strip() for d in deliverables if d.strip()]
        with self._conn() as conn:
            cur = conn.execute(
                """
                INSERT INTO projects (
                    name, client_name, hourly_rate_usd, original_fee_usd,
                    included_revisions, deliverables_json, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    name.strip(),
                    client_name.strip(),
                    float(hourly_rate_usd),
                    float(original_fee_usd),
                    int(included_revisions),
                    json.dumps(clean_delivs),
                    utc_now(),
                ),
            )
            return int(cur.lastrowid)

    def list_projects(self) -> list[dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute("SELECT * FROM projects ORDER BY id DESC").fetchall()
            out = []
            for r in rows:
                item = dict(r)
                item["deliverables"] = json.loads(item.get("deliverables_json") or "[]")
                out.append(item)
            return out

    def get_project(self, project_id: int) -> dict[str, Any] | None:
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
            if not row:
                return None
            item = dict(row)
            item["deliverables"] = json.loads(item.get("deliverables_json") or "[]")
            return item

    def next_change_order_code(self, project_id: int) -> str:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM change_orders WHERE project_id = ?",
                (project_id,),
            ).fetchone()
            num = int(row["cnt"]) + 1 if row else 1
            return f"CO-{project_id:02d}-{num:03d}"

    def create_change_order(
        self,
        project_id: int,
        request_summary: str,
        raw_client_message: str,
        classification: str,
        estimated_hours: float,
        additional_fee_usd: float,
        timeline_days_added: int,
        diplomatic_reply: str,
        document_markdown: str,
        document_html: str,
    ) -> tuple[int, str]:
        code = self.next_change_order_code(project_id)
        with self._conn() as conn:
            cur = conn.execute(
                """
                INSERT INTO change_orders (
                    code, project_id, request_summary, raw_client_message, classification,
                    estimated_hours, additional_fee_usd, timeline_days_added, status,
                    diplomatic_reply, document_markdown, document_html, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'DRAFT', ?, ?, ?, ?)
                """,
                (
                    code,
                    project_id,
                    request_summary.strip(),
                    raw_client_message.strip(),
                    classification,
                    float(estimated_hours),
                    float(additional_fee_usd),
                    int(timeline_days_added),
                    diplomatic_reply,
                    document_markdown,
                    document_html,
                    utc_now(),
                ),
            )
            return int(cur.lastrowid), code

    def update_change_order_status(self, change_order_id: int, status: str) -> None:
        with self._conn() as conn:
            conn.execute(
                "UPDATE change_orders SET status = ? WHERE id = ?",
                (status.upper(), change_order_id),
            )

    def list_change_orders(self, project_id: int | None = None) -> list[dict[str, Any]]:
        sql = """
            SELECT co.*, p.name AS project_name, p.client_name
            FROM change_orders co
            JOIN projects p ON p.id = co.project_id
        """
        params: list[Any] = []
        if project_id is not None:
            sql += " WHERE co.project_id = ?"
            params.append(project_id)
        sql += " ORDER BY co.id DESC"
        with self._conn() as conn:
            rows = conn.execute(sql, params).fetchall()
            return [dict(r) for r in rows]

    def get_margin_metrics(self) -> dict[str, float | int]:
        with self._conn() as conn:
            rows = conn.execute("SELECT status, additional_fee_usd FROM change_orders").fetchall()
        total_proposed = 0.0
        total_approved = 0.0
        approved_count = 0
        for r in rows:
            fee = float(r["additional_fee_usd"] or 0.0)
            total_proposed += fee
            if r["status"] == "APPROVED":
                total_approved += fee
                approved_count += 1
        return {
            "change_orders_count": len(rows),
            "approved_count": approved_count,
            "total_proposed_usd": round(total_proposed, 2),
            "total_approved_margin_saved_usd": round(total_approved, 2),
        }
