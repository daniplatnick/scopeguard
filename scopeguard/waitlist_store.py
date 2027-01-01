"""Privacy-safe, pluggable persistent storage for ScopeGuard Pro Early-Access sign-ups.

Supports:
  1. Supabase Free Tier REST API (persistent across Streamlit restarts; configure SUPABASE_URL + SUPABASE_KEY in Streamlit Secrets).
  2. Local SQLite fallback (for local development & automated tests).

Enforces:
  - Explicit opt-in consent required before storing any email.
  - Email normalization & validation.
  - Self-service unsubscribe / permanent data deletion (GDPR/privacy compliant).
  - Never exposes other users' emails in the public UI.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")

PRO_FEATURE_OPTIONS = [
    "Unlimited Projects & Change Orders",
    "Custom Branded / White-Label PDF Change Orders",
    "Client One-Click Approval Link & E-Signature",
    "Automatic Invoice / Stripe Payment Link Generation",
    "AI Scope-Creep Detection Directly From Email/Slack",
    "Multi-User Agency Team Workspace",
]

CUSTOMER_SEGMENTS = [
    "Freelance Developer / Engineer",
    "Web / UI / UX Designer",
    "Consultant / Fractional Executive",
    "Small Agency Owner (2-15 staff)",
    "Copywriter / Marketer / Creative",
    "Other Independent Service Provider",
]

CONSENT_WORDING = (
    "I voluntarily consent to ScopeGuard storing my email and feature preferences solely to notify me "
    "about ScopeGuard Pro early access and product updates. Optional, never sold, delete anytime."
)

WAITLIST_SCHEMA = """
CREATE TABLE IF NOT EXISTS pro_waitlist (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL UNIQUE,
    segment TEXT NOT NULL,
    requested_features_json TEXT NOT NULL DEFAULT '[]',
    willing_price_tier TEXT NOT NULL DEFAULT '$15/mo Pro',
    consent_given INTEGER NOT NULL DEFAULT 1,
    marketing_opt_in INTEGER NOT NULL DEFAULT 0,
    consent_timestamp TEXT NOT NULL DEFAULT '',
    consent_wording TEXT NOT NULL DEFAULT '',
    referral_source TEXT NOT NULL DEFAULT 'direct',
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
"""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def validate_email(email: str) -> str | None:
    clean = email.strip().lower()
    if not clean or len(clean) > 254 or not EMAIL_RE.match(clean):
        return None
    return clean


class WaitlistStore:
    """Persistent store for Pro early-access sign-ups with Supabase cloud backend + SQLite fallback."""

    def __init__(
        self,
        db_path: Path | str,
        supabase_url: str | None = None,
        supabase_key: str | None = None,
    ) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.supabase_url = (supabase_url or os.environ.get("SUPABASE_URL", "")).strip().rstrip("/")
        self.supabase_key = (supabase_key or os.environ.get("SUPABASE_KEY", "")).strip()
        with self._conn() as conn:
            conn.executescript(WAITLIST_SCHEMA)
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(pro_waitlist)").fetchall()}
            if "marketing_opt_in" not in cols:
                conn.execute("ALTER TABLE pro_waitlist ADD COLUMN marketing_opt_in INTEGER NOT NULL DEFAULT 0")
            if "consent_timestamp" not in cols:
                conn.execute("ALTER TABLE pro_waitlist ADD COLUMN consent_timestamp TEXT NOT NULL DEFAULT ''")
            if "consent_wording" not in cols:
                conn.execute("ALTER TABLE pro_waitlist ADD COLUMN consent_wording TEXT NOT NULL DEFAULT ''")
            if "referral_source" not in cols:
                conn.execute("ALTER TABLE pro_waitlist ADD COLUMN referral_source TEXT NOT NULL DEFAULT 'direct'")

    @property
    def persistence_mode(self) -> str:
        if self.supabase_url and self.supabase_key:
            return "CLOUD_SUPABASE"
        return "LOCAL_SQLITE"

    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _supabase_headers(self) -> dict[str, str]:
        return {
            "apikey": self.supabase_key,
            "Authorization": f"Bearer {self.supabase_key}",
            "Content-Type": "application/json",
            "Prefer": "resolution=merge-duplicates,return=minimal",
        }

    def subscribe(
        self,
        email: str,
        segment: str,
        requested_features: list[str],
        willing_price_tier: str,
        consent_given: bool,
        notes: str = "",
        marketing_opt_in: bool = False,
        consent_wording: str = CONSENT_WORDING,
        referral_source: str = "direct",
    ) -> dict[str, Any]:
        if not consent_given:
            return {"ok": False, "error": "Explicit consent is required before saving your email."}
        clean_email = validate_email(email)
        if not clean_email:
            return {"ok": False, "error": "Please enter a valid email address."}

        now = _utc_now()
        clean_features = [f.strip() for f in requested_features if f.strip()]
        clean_source = re.sub(r"[^a-zA-Z0-9_\-]", "", referral_source.strip().lower())[:40] or "direct"
        audit_note = (
            f"{notes.strip()[:300]} | consent_ts={now} | marketing_opt_in={bool(marketing_opt_in)} | source={clean_source}"
        ).strip(" |")

        if self.persistence_mode == "CLOUD_SUPABASE":
            import urllib.request

            payload = json.dumps(
                {
                    "email": clean_email,
                    "segment": segment,
                    "requested_features": clean_features,
                    "willing_price_tier": willing_price_tier,
                    "consent_given": True,
                    "notes": audit_note[:500],
                    "created_at": now,
                }
            ).encode("utf-8")
            req = urllib.request.Request(
                f"{self.supabase_url}/rest/v1/pro_waitlist?on_conflict=email",
                data=payload,
                headers=self._supabase_headers(),
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=10) as resp:
                    if resp.status not in (200, 201, 204):
                        return {"ok": False, "error": f"Cloud storage returned HTTP {resp.status}"}
                return {
                    "ok": True,
                    "mode": self.persistence_mode,
                    "consent_timestamp": now,
                    "marketing_opt_in": bool(marketing_opt_in),
                    "referral_source": clean_source,
                    "message": "Saved to Pro Early-Access waitlist.",
                }
            except Exception:
                return {"ok": False, "error": "Temporary cloud storage error — please try again in a moment."}

        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO pro_waitlist (
                    email, segment, requested_features_json, willing_price_tier,
                    consent_given, marketing_opt_in, consent_timestamp, consent_wording,
                    referral_source, notes, created_at
                )
                VALUES (?, ?, ?, ?, 1, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(email) DO UPDATE SET
                    segment = excluded.segment,
                    requested_features_json = excluded.requested_features_json,
                    willing_price_tier = excluded.willing_price_tier,
                    marketing_opt_in = excluded.marketing_opt_in,
                    consent_timestamp = excluded.consent_timestamp,
                    consent_wording = excluded.consent_wording,
                    referral_source = excluded.referral_source,
                    notes = excluded.notes
                """,
                (
                    clean_email,
                    segment,
                    json.dumps(clean_features),
                    willing_price_tier,
                    1 if marketing_opt_in else 0,
                    now,
                    consent_wording,
                    clean_source,
                    audit_note[:500],
                    now,
                ),
            )
        return {
            "ok": True,
            "mode": self.persistence_mode,
            "consent_timestamp": now,
            "marketing_opt_in": bool(marketing_opt_in),
            "referral_source": clean_source,
            "message": "Saved to Pro Early-Access waitlist.",
        }

    def unsubscribe_and_delete(self, email: str) -> dict[str, Any]:
        """Permanently delete a user's waitlist record upon self-service request."""
        clean_email = validate_email(email)
        if not clean_email:
            return {"ok": False, "error": "Please enter a valid email address."}

        if self.persistence_mode == "CLOUD_SUPABASE":
            import urllib.parse
            import urllib.request

            encoded = urllib.parse.quote(clean_email, safe="")
            req = urllib.request.Request(
                f"{self.supabase_url}/rest/v1/pro_waitlist?email=eq.{encoded}",
                headers=self._supabase_headers(),
                method="DELETE",
            )
            try:
                with urllib.request.urlopen(req, timeout=10) as resp:
                    if resp.status not in (200, 204):
                        return {"ok": False, "error": f"Cloud deletion returned HTTP {resp.status}"}
                return {"ok": True, "deleted": True, "message": "If that email was on our list, it has been permanently deleted."}
            except Exception:
                return {"ok": False, "error": "Temporary cloud storage error — please try again in a moment."}

        with self._conn() as conn:
            cur = conn.execute("DELETE FROM pro_waitlist WHERE email = ?", (clean_email,))
            deleted = cur.rowcount > 0
        return {
            "ok": True,
            "deleted": deleted,
            "message": "If that email was on our list, it has been permanently deleted.",
        }

    def get_aggregate_stats(self) -> dict[str, Any]:
        """Return strictly anonymized aggregate counts (NEVER exposes individual emails)."""
        with self._conn() as conn:
            rows = conn.execute("SELECT segment, willing_price_tier FROM pro_waitlist").fetchall()
        segments: dict[str, int] = {}
        tiers: dict[str, int] = {}
        for r in rows:
            segments[r["segment"]] = segments.get(r["segment"], 0) + 1
            tiers[r["willing_price_tier"]] = tiers.get(r["willing_price_tier"], 0) + 1
        return {
            "total_signups": len(rows),
            "persistence_mode": self.persistence_mode,
            "by_segment": segments,
            "by_tier": tiers,
        }
