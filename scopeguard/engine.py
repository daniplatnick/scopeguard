"""Scope-creep classification, cost/timeline calculator, and diplomatic reply engine."""

from __future__ import annotations

import math
from dataclasses import dataclass


EXPANSION_SIGNALS = (
    "also add",
    "one more",
    "extra page",
    "new feature",
    "integration",
    "redesign",
    "mobile app",
    "dashboard",
    "migration",
    "another revision",
    "quick tweak",
    "while you're at it",
    "can we also",
    "add a",
    "build a",
    "connect to",
    "export to",
    "login",
    "payment",
    "stripe",
)

CLARIFICATION_SIGNALS = (
    "minor",
    "typo",
    "color",
    "font",
    "adjust",
    "tweak",
    "swap image",
    "copy change",
)


@dataclass
class ScopeAssessment:
    classification: str  # IN_SCOPE | CLARIFICATION_NEEDED | OUT_OF_SCOPE
    confidence: str
    rationale: str
    estimated_hours: float
    additional_fee_usd: float
    timeline_days_added: int
    margin_impact_pct: float


def assess_scope_request(
    raw_message: str,
    deliverables: list[str],
    hourly_rate_usd: float,
    original_fee_usd: float,
    estimated_hours: float,
    revisions_used: int = 0,
    included_revisions: int = 2,
) -> ScopeAssessment:
    """Evaluate a client request against the baseline scope and compute financial/schedule impact."""
    lower = raw_message.lower()
    deliv_tokens = {
        tok
        for d in deliverables
        for tok in d.lower().split()
        if len(tok) >= 4
    }
    msg_tokens = {tok.strip(".,!?:;()[]") for tok in lower.split() if len(tok.strip(".,!?:;()[]")) >= 4}
    overlap = len(deliv_tokens & msg_tokens)

    expansion_hits = [kw for kw in EXPANSION_SIGNALS if kw in lower]
    clarification_hits = [kw for kw in CLARIFICATION_SIGNALS if kw in lower]

    if revisions_used >= included_revisions and estimated_hours > 0:
        classification = "OUT_OF_SCOPE"
        confidence = "High"
        rationale = (
            f"Included revision cap ({included_revisions}) has been reached; "
            "additional rounds should be billed via Change Order."
        )
    elif expansion_hits or estimated_hours >= 2.0:
        classification = "OUT_OF_SCOPE"
        confidence = "High" if expansion_hits else "Medium"
        matched = ", ".join(expansion_hits[:3]) if expansion_hits else f"{estimated_hours:.1f}h effort"
        rationale = f"Request introduces net-new scope outside original deliverables ({matched})."
    elif clarification_hits and overlap > 0 and estimated_hours <= 1.0:
        classification = "IN_SCOPE"
        confidence = "Medium"
        rationale = "Small refinement aligned with existing deliverables and under 1 hour."
    else:
        classification = "CLARIFICATION_NEEDED"
        confidence = "Medium"
        rationale = "Request partially overlaps existing scope; confirm boundaries before starting work."

    billable_hours = 0.0 if classification == "IN_SCOPE" else max(0.0, float(estimated_hours))
    additional_fee = round(billable_hours * float(hourly_rate_usd), 2)
    timeline_days = 0 if billable_hours <= 0 else max(1, math.ceil(billable_hours / 4.0))
    margin_pct = round((additional_fee / original_fee_usd) * 100.0, 1) if original_fee_usd > 0 else 0.0

    return ScopeAssessment(
        classification=classification,
        confidence=confidence,
        rationale=rationale,
        estimated_hours=billable_hours,
        additional_fee_usd=additional_fee,
        timeline_days_added=timeline_days,
        margin_impact_pct=margin_pct,
    )


def draft_diplomatic_reply(
    client_name: str,
    project_name: str,
    request_summary: str,
    code: str,
    additional_fee_usd: float,
    timeline_days_added: int,
    tone: str = "Warm & Collaborative",
) -> str:
    """Draft a ready-to-send diplomatic response protecting freelancer margin without friction."""
    fee_str = f"${additional_fee_usd:,.2f}"
    day_word = "business day" if timeline_days_added == 1 else "business days"

    if tone == "Direct & Professional":
        return (
            f"Hi {client_name},\n\n"
            f"Thanks for sending over the request regarding {request_summary} for {project_name}. "
            f"Because this falls outside our original project scope, I have prepared Change Order {code} to cover it.\n\n"
            f"- Additional investment: {fee_str}\n"
            f"- Schedule adjustment: +{timeline_days_added} {day_word}\n\n"
            "Please reply with your approval on the attached Change Order and I will add this to the schedule right away.\n\n"
            "Best regards,"
        )
    if tone == "Firm Boundary":
        return (
            f"Hi {client_name},\n\n"
            f"I reviewed your request for {request_summary} on {project_name}. "
            f"To keep our current milestones on track, work outside the agreed deliverables requires a signed Change Order ({code}).\n\n"
            f"- Scope addition fee: {fee_str}\n"
            f"- Revised delivery impact: +{timeline_days_added} {day_word}\n\n"
            "Let me know if you would like to approve Change Order "
            f"{code} or defer this item to Phase 2.\n\n"
            "Best regards,"
        )

    return (
        f"Hi {client_name},\n\n"
        f"Great idea — adding {request_summary} will make {project_name} even stronger! "
        f"Since it wasn't part of our original scope, I put together a quick Change Order ({code}) so everything stays transparent:\n\n"
        f"- Additional cost: {fee_str}\n"
        f"- Estimated timeline addition: +{timeline_days_added} {day_word}\n\n"
        "If that looks good to you, just reply 'Approved' (or sign the attached Change Order) and I'll get started right away. "
        "Otherwise, we can happily keep our current scope and revisit this in a follow-up phase!\n\n"
        "Warm regards,"
    )
