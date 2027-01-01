"""Automated unit, privacy, and integration tests for ScopeGuard MVP."""

from pathlib import Path

from scopeguard.documents import render_change_order_html, render_change_order_markdown
from scopeguard.engine import assess_scope_request, draft_diplomatic_reply
from scopeguard.storage import ScopeGuardStore
from scopeguard.waitlist_store import WaitlistStore


def test_out_of_scope_assessment_and_pricing() -> None:
    res = assess_scope_request(
        raw_message="Hey, while you're at it can we also add a Stripe payment integration and login portal?",
        deliverables=["5-page marketing website", "Contact form"],
        hourly_rate_usd=120.0,
        original_fee_usd=2400.0,
        estimated_hours=6.0,
    )
    assert res.classification == "OUT_OF_SCOPE"
    assert res.additional_fee_usd == 720.0
    assert res.timeline_days_added == 2
    assert res.margin_impact_pct == 30.0


def test_revision_cap_triggers_out_of_scope() -> None:
    res = assess_scope_request(
        raw_message="Please adjust the headline font and color slightly.",
        deliverables=["Homepage design"],
        hourly_rate_usd=100.0,
        original_fee_usd=1000.0,
        estimated_hours=1.5,
        revisions_used=2,
        included_revisions=2,
    )
    assert res.classification == "OUT_OF_SCOPE"
    assert res.additional_fee_usd == 150.0


def test_diplomatic_reply_and_document_rendering() -> None:
    reply = draft_diplomatic_reply(
        client_name="Alex",
        project_name="Acme Redesign",
        request_summary="Stripe checkout integration",
        code="CO-01-001",
        additional_fee_usd=720.0,
        timeline_days_added=2,
        tone="Warm & Collaborative",
    )
    assert "CO-01-001" in reply
    assert "$720.00" in reply

    md = render_change_order_markdown(
        code="CO-01-001",
        project_name="Acme Redesign",
        client_name="Alex",
        request_summary="Stripe checkout integration",
        rationale="Net-new feature outside baseline.",
        estimated_hours=6.0,
        hourly_rate_usd=120.0,
        additional_fee_usd=720.0,
        timeline_days_added=2,
        original_deliverables=["5-page website"],
    )
    html_doc = render_change_order_html(
        code="CO-01-001",
        project_name="Acme Redesign",
        client_name="Alex",
        request_summary="Stripe checkout integration",
        rationale="Net-new feature outside baseline.",
        estimated_hours=6.0,
        hourly_rate_usd=120.0,
        additional_fee_usd=720.0,
        timeline_days_added=2,
        original_deliverables=["5-page website"],
    )
    assert "CHANGE ORDER — CO-01-001" in md
    assert "CHANGE ORDER CO-01-001" in html_doc


def test_storage_lifecycle_and_margin_tracking(tmp_path: Path) -> None:
    store = ScopeGuardStore(tmp_path / "sg.db")
    pid = store.create_project(
        name="Acme Redesign",
        client_name="Alex",
        hourly_rate_usd=120.0,
        original_fee_usd=3000.0,
        included_revisions=2,
        deliverables=["Landing page", "Contact form"],
    )
    co_id, code = store.create_change_order(
        project_id=pid,
        request_summary="Stripe checkout",
        raw_client_message="Also add Stripe checkout",
        classification="OUT_OF_SCOPE",
        estimated_hours=6.0,
        additional_fee_usd=720.0,
        timeline_days_added=2,
        diplomatic_reply="Hi Alex...",
        document_markdown="# CO",
        document_html="<html></html>",
    )
    assert code == "CO-01-001"
    store.update_change_order_status(co_id, "APPROVED")
    metrics = store.get_margin_metrics()
    assert metrics["approved_count"] == 1
    assert metrics["total_approved_margin_saved_usd"] == 720.0


def test_pro_waitlist_consent_validation_and_deletion(tmp_path: Path) -> None:
    wl = WaitlistStore(tmp_path / "wl.db")

    # Consent is strictly mandatory
    no_consent = wl.subscribe(
        email="dev@example.com",
        segment="Freelance Developer / Engineer",
        requested_features=["Unlimited Projects & Change Orders"],
        willing_price_tier="$15/mo Pro Freelancer",
        consent_given=False,
    )
    assert no_consent["ok"] is False

    # Invalid email rejected
    bad_email = wl.subscribe(
        email="not-an-email",
        segment="Freelance Developer / Engineer",
        requested_features=[],
        willing_price_tier="$15/mo Pro Freelancer",
        consent_given=True,
    )
    assert bad_email["ok"] is False

    # Valid opt-in succeeds and updates aggregate stats without exposing emails
    ok = wl.subscribe(
        email="Founder@Agency.io",
        segment="Small Agency Owner (2-15 staff)",
        requested_features=["Client One-Click Approval Link & E-Signature"],
        willing_price_tier="$29/mo Boutique Agency",
        consent_given=True,
    )
    assert ok["ok"] is True
    stats = wl.get_aggregate_stats()
    assert stats["total_signups"] == 1
    assert "founder@agency.io" not in str(stats).lower()

    # Self-service unsubscribe permanently deletes the record
    deleted = wl.unsubscribe_and_delete("founder@agency.io")
    assert deleted["ok"] is True
    assert deleted["deleted"] is True
    assert wl.get_aggregate_stats()["total_signups"] == 0
