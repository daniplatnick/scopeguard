"""ScopeGuard — Standalone Freelancer Scope-Creep & Change-Order Generator Web App."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import streamlit as st

from scopeguard.documents import render_change_order_html, render_change_order_markdown
from scopeguard.engine import assess_scope_request, draft_diplomatic_reply
from scopeguard.storage import ScopeGuardStore
from scopeguard.waitlist_store import CONSENT_WORDING, CUSTOMER_SEGMENTS, PRO_FEATURE_OPTIONS, WaitlistStore

st.set_page_config(
    page_title="ScopeGuard — Scope-Creep & Change-Order Generator",
    page_icon="🛡️",
    layout="wide",
)

DB_PATH = Path(__file__).resolve().parent / "scopeguard.db"
store = ScopeGuardStore(DB_PATH)

# Optional zero-cost Supabase persistent backend loaded strictly from Streamlit Secrets (never hardcoded)
_sb_url = ""
_sb_key = ""
try:
    _sb_url = str(st.secrets.get("SUPABASE_URL", ""))
    _sb_key = str(st.secrets.get("SUPABASE_KEY", ""))
except Exception:
    pass

waitlist = WaitlistStore(DB_PATH, supabase_url=_sb_url, supabase_key=_sb_key)

st.title("🛡️ ScopeGuard")
st.caption("Turn out-of-scope client requests into polite, billable Change Orders in 60 seconds.")

metrics = store.get_margin_metrics()
c1, c2, c3, c4 = st.columns(4)
c1.metric("Change Orders Created", metrics["change_orders_count"])
c2.metric("Approved Change Orders", metrics["approved_count"])
c3.metric("Total Proposed Value", f"${metrics['total_proposed_usd']:,.2f}")
c4.metric("Verified Margin Protected", f"${metrics['total_approved_margin_saved_usd']:,.2f}")

tab1, tab2, tab3, tab4 = st.tabs(
    [
        "1. Analyze Request & Generate Change Order",
        "2. Client Projects",
        "3. Change-Order Ledger",
        "⭐ 4. ScopeGuard Pro (Early Access)",
    ]
)

with tab2:
    st.subheader("Create Project Scope Baseline")
    with st.form("new_project_form", clear_on_submit=True):
        col_a, col_b = st.columns(2)
        p_name = col_a.text_input("Project Name", placeholder="e.g., Acme Website Redesign")
        c_name = col_b.text_input("Client Name", placeholder="e.g., Sarah Chen")
        col_c, col_d, col_e = st.columns(3)
        rate = col_c.number_input("Hourly Rate (USD)", min_value=10.0, value=120.0, step=5.0)
        fee = col_d.number_input("Original Project Fee (USD)", min_value=0.0, value=3000.0, step=100.0)
        revs = col_e.number_input("Included Revision Rounds", min_value=0, value=2, step=1)
        delivs_raw = st.text_area(
            "Original Agreed Deliverables (one per line)",
            placeholder="5-page responsive website\nContact form setup\nBasic SEO metadata",
            height=100,
        )
        if st.form_submit_button("Save Project Baseline", type="primary"):
            if p_name.strip() and c_name.strip():
                store.create_project(
                    name=p_name,
                    client_name=c_name,
                    hourly_rate_usd=float(rate),
                    original_fee_usd=float(fee),
                    included_revisions=int(revs),
                    deliverables=delivs_raw.splitlines(),
                )
                st.success(f"Saved project baseline '{p_name}'.")
                st.rerun()
            else:
                st.error("Project Name and Client Name are required.")

    projects = store.list_projects()
    if projects:
        st.dataframe(
            pd.DataFrame(projects)[["id", "name", "client_name", "hourly_rate_usd", "original_fee_usd", "included_revisions"]],
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.info("Create your first client project baseline above to start analyzing scope requests.")

with tab1:
    projects = store.list_projects()
    if not projects:
        st.info("Add a client project in the **2. Client Projects** tab first.")
    else:
        selected_pid = st.selectbox(
            "Select Project",
            [p["id"] for p in projects],
            format_func=lambda pid: next(f"{p['name']} ({p['client_name']})" for p in projects if p["id"] == pid),
        )
        proj = store.get_project(selected_pid)
        assert proj is not None

        with st.expander("Original Scope Baseline", expanded=False):
            for d in proj["deliverables"]:
                st.write(f"- {d}")

        raw_msg = st.text_area(
            "Paste the client's email, Slack, or WhatsApp request",
            placeholder="Hey! Quick favor — while you're at it, can we also add a customer login portal and Stripe checkout?",
            height=110,
        )
        col1, col2, col3, col4 = st.columns(4)
        req_summary = col1.text_input("Short Change Title", placeholder="e.g., Customer login + Stripe checkout")
        est_hours = col2.number_input("Estimated Extra Hours", min_value=0.0, value=6.0, step=0.5)
        revs_used = col3.number_input("Revision Rounds Already Used", min_value=0, value=0, step=1)
        tone = col4.selectbox("Reply Tone", ["Warm & Collaborative", "Direct & Professional", "Firm Boundary"])

        if st.button("⚡ Analyze Scope & Generate Change Order", type="primary"):
            if not raw_msg.strip():
                st.error("Please paste the client's request message.")
            else:
                assessment = assess_scope_request(
                    raw_message=raw_msg,
                    deliverables=proj["deliverables"],
                    hourly_rate_usd=proj["hourly_rate_usd"],
                    original_fee_usd=proj["original_fee_usd"],
                    estimated_hours=float(est_hours),
                    revisions_used=int(revs_used),
                    included_revisions=int(proj["included_revisions"]),
                )
                code_preview = store.next_change_order_code(proj["id"])
                title_clean = req_summary.strip() or raw_msg.strip()[:80]
                reply_text = draft_diplomatic_reply(
                    client_name=proj["client_name"],
                    project_name=proj["name"],
                    request_summary=title_clean,
                    code=code_preview,
                    additional_fee_usd=assessment.additional_fee_usd,
                    timeline_days_added=assessment.timeline_days_added,
                    tone=tone,
                )
                doc_md = render_change_order_markdown(
                    code=code_preview,
                    project_name=proj["name"],
                    client_name=proj["client_name"],
                    request_summary=title_clean,
                    rationale=assessment.rationale,
                    estimated_hours=assessment.estimated_hours,
                    hourly_rate_usd=proj["hourly_rate_usd"],
                    additional_fee_usd=assessment.additional_fee_usd,
                    timeline_days_added=assessment.timeline_days_added,
                    original_deliverables=proj["deliverables"],
                )
                doc_html = render_change_order_html(
                    code=code_preview,
                    project_name=proj["name"],
                    client_name=proj["client_name"],
                    request_summary=title_clean,
                    rationale=assessment.rationale,
                    estimated_hours=assessment.estimated_hours,
                    hourly_rate_usd=proj["hourly_rate_usd"],
                    additional_fee_usd=assessment.additional_fee_usd,
                    timeline_days_added=assessment.timeline_days_added,
                    original_deliverables=proj["deliverables"],
                )
                _co_id, saved_code = store.create_change_order(
                    project_id=proj["id"],
                    request_summary=title_clean,
                    raw_client_message=raw_msg,
                    classification=assessment.classification,
                    estimated_hours=assessment.estimated_hours,
                    additional_fee_usd=assessment.additional_fee_usd,
                    timeline_days_added=assessment.timeline_days_added,
                    diplomatic_reply=reply_text,
                    document_markdown=doc_md,
                    document_html=doc_html,
                )
                st.success(
                    f"Saved **{saved_code}** | Classification: **{assessment.classification}** "
                    f"| Additional Fee: **${assessment.additional_fee_usd:,.2f}** "
                    f"| Timeline: **+{assessment.timeline_days_added} day(s)**"
                )
                st.subheader("Ready-to-Send Diplomatic Client Reply")
                st.code(reply_text, language="text")

                dl1, dl2 = st.columns(2)
                dl1.download_button(
                    "📄 Download Printable Change Order (HTML / Print to PDF)",
                    data=doc_html,
                    file_name=f"{saved_code}.html",
                    mime="text/html",
                )
                dl2.download_button(
                    "📝 Download Change Order (Markdown)",
                    data=doc_md,
                    file_name=f"{saved_code}.md",
                    mime="text/markdown",
                )

with tab3:
    st.subheader("Saved Change Orders")
    orders = store.list_change_orders()
    if not orders:
        st.info("No change orders generated yet.")
    else:
        st.dataframe(
            pd.DataFrame(orders)[
                ["id", "code", "project_name", "client_name", "classification", "estimated_hours", "additional_fee_usd", "status", "created_at"]
            ],
            use_container_width=True,
            hide_index=True,
        )
        sel_co = st.selectbox(
            "Update Change Order Status",
            [o["id"] for o in orders],
            format_func=lambda cid: next(f"{o['code']} — {o['request_summary']} ({o['status']})" for o in orders if o["id"] == cid),
        )
        new_status = st.selectbox("New Status", ["DRAFT", "SENT", "APPROVED", "DECLINED"])
        if st.button("Update Status"):
            store.update_change_order_status(sel_co, new_status)
            st.success("Status updated.")
            st.rerun()

with tab4:
    st.subheader("⭐ ScopeGuard Pro — Early Access & Upgrade Interest")
    st.markdown(
        """
**Protect more margin with zero CRM bloat.**  
ScopeGuard's core Change-Order generator is free to try. Join the **Pro Early-Access** list to lock in founder pricing when Pro launches:

| Plan | Target Price | Included |
| :--- | :---: | :--- |
| **Free Starter** | **$0/mo** | Core scope analyzer, 2 projects, standard HTML/Markdown Change Orders |
| **Pro Freelancer** | **$15/mo** | Unlimited projects & Change Orders, custom branding/white-label PDF, client 1-click approval links, AI email/Slack detection |
| **Boutique Agency** | **$29/mo** | Everything in Pro + multi-user agency team workspace & portfolio margin dashboard |
"""
    )

    with st.form("pro_waitlist_form", clear_on_submit=True):
        w_email = st.text_input("Work Email Address", placeholder="you@yourdomain.com")
        col_s, col_p = st.columns(2)
        w_segment = col_s.selectbox("Your Role / Business Type", CUSTOMER_SEGMENTS)
        w_tier = col_p.selectbox(
            "Which plan fits you best?",
            ["$15/mo Pro Freelancer", "$29/mo Boutique Agency", "Interested in Free Tier Only"],
        )
        w_features = st.multiselect(
            "Which Pro features would save you the most time or money?",
            PRO_FEATURE_OPTIONS,
            default=[PRO_FEATURE_OPTIONS[0], PRO_FEATURE_OPTIONS[2]],
        )
        w_notes = st.text_input("Biggest scope-creep headache right now? (optional)", max_chars=250)
        w_consent = st.checkbox(
            CONSENT_WORDING,
            value=False,
        )
        w_mkt_opt_in = st.checkbox(
            "(Optional) Also send me occasional ScopeGuard tips & product launch announcements. Unchecked by default; unsubscribe anytime.",
            value=False,
        )
        submitted_waitlist = st.form_submit_button("🚀 Request Pro Early Access", type="primary")
        if submitted_waitlist:
            utm_src = "direct"
            try:
                utm_src = str(st.query_params.get("utm_source", "direct"))
            except Exception:
                pass
            res = waitlist.subscribe(
                email=w_email,
                segment=w_segment,
                requested_features=w_features,
                willing_price_tier=w_tier,
                consent_given=w_consent,
                notes=w_notes,
                marketing_opt_in=w_mkt_opt_in,
                consent_wording=CONSENT_WORDING,
                referral_source=utm_src,
            )
            if res["ok"]:
                st.success("Thank you! You're on the ScopeGuard Pro Early-Access list. You will only hear from us when Pro opens.")
            else:
                st.error(res["error"])

    with st.expander("🔒 Privacy Policy & Unsubscribe / Delete My Data"):
        st.markdown(
            """
**Privacy Commitment:**
- We collect only the email address, role, and feature preferences you voluntarily submit above.
- Your information is **never sold, rented, or shared** with third parties and is never displayed publicly.
- You can permanently delete your email and all associated preferences at any time using the form below.
"""
        )
        del_email = st.text_input("Enter your email to unsubscribe and permanently delete your data", key="unsub_email")
        if st.button("🗑️ Unsubscribe & Permanently Delete My Data"):
            del_res = waitlist.unsubscribe_and_delete(del_email)
            if del_res["ok"]:
                st.info(del_res["message"])
            else:
                st.error(del_res["error"])
