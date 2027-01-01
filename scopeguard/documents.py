"""Client-ready Markdown and printable HTML Change-Order document generators."""

from __future__ import annotations

import html
from datetime import datetime, timezone


def render_change_order_markdown(
    code: str,
    project_name: str,
    client_name: str,
    request_summary: str,
    rationale: str,
    estimated_hours: float,
    hourly_rate_usd: float,
    additional_fee_usd: float,
    timeline_days_added: int,
    original_deliverables: list[str],
) -> str:
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    delivs_md = "\n".join(f"- {d}" for d in original_deliverables) or "- Original signed proposal"
    return f"""# CHANGE ORDER — {code}

**Date:** {today}  
**Project:** {project_name}  
**Client:** {client_name}

---

## 1. Requested Scope Addition
{request_summary}

## 2. Scope Assessment
{rationale}

## 3. Original Baseline Reference
{delivs_md}

## 4. Cost & Schedule Impact
| Item | Details |
| :--- | :--- |
| Estimated Effort | {estimated_hours:.1f} hours @ ${hourly_rate_usd:,.2f}/hr |
| **Additional Fee** | **${additional_fee_usd:,.2f} USD** |
| **Timeline Impact** | **+{timeline_days_added} business day(s)** |

## 5. Authorization
By replying "Approved" or signing below, Client authorizes the additional work and fee outlined in Change Order **{code}**.

- **Client Signature:** ___________________________  **Date:** ____________
- **Provider Signature:** _________________________  **Date:** ____________
"""


def render_change_order_html(
    code: str,
    project_name: str,
    client_name: str,
    request_summary: str,
    rationale: str,
    estimated_hours: float,
    hourly_rate_usd: float,
    additional_fee_usd: float,
    timeline_days_added: int,
    original_deliverables: list[str],
) -> str:
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    e = html.escape
    delivs_html = "".join(f"<li>{e(d)}</li>" for d in original_deliverables) or "<li>Original signed proposal</li>"
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>Change Order {e(code)} — {e(project_name)}</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; color: #1e293b; max-width: 760px; margin: 32px auto; padding: 24px; line-height: 1.55; }}
  .header {{ display: flex; justify-content: space-between; border-bottom: 2px solid #0f172a; padding-bottom: 12px; margin-bottom: 24px; }}
  h1 {{ margin: 0; font-size: 24px; color: #0f172a; }}
  .meta {{ font-size: 14px; color: #475569; text-align: right; }}
  h2 {{ font-size: 16px; color: #0f172a; margin-top: 24px; border-bottom: 1px solid #e2e8f0; padding-bottom: 4px; }}
  table {{ width: 100%; border-collapse: collapse; margin-top: 12px; }}
  th, td {{ text-align: left; padding: 10px; border: 1px solid #cbd5e1; }}
  th {{ background: #f8fafc; }}
  .sig-box {{ margin-top: 32px; display: grid; grid-template-columns: 1fr 1fr; gap: 24px; }}
  .sig-line {{ border-top: 1px solid #334155; padding-top: 6px; margin-top: 36px; font-size: 13px; color: #475569; }}
</style>
</head>
<body>
  <div class="header">
    <div>
      <h1>CHANGE ORDER {e(code)}</h1>
      <div>{e(project_name)}</div>
    </div>
    <div class="meta">
      <div><strong>Date:</strong> {today}</div>
      <div><strong>Client:</strong> {e(client_name)}</div>
    </div>
  </div>
  <h2>1. Requested Scope Addition</h2>
  <p>{e(request_summary)}</p>
  <h2>2. Scope Assessment</h2>
  <p>{e(rationale)}</p>
  <h2>3. Original Scope Baseline</h2>
  <ul>{delivs_html}</ul>
  <h2>4. Cost &amp; Schedule Impact</h2>
  <table>
    <tr><th>Estimated Effort</th><td>{estimated_hours:.1f} hours @ ${hourly_rate_usd:,.2f}/hr</td></tr>
    <tr><th>Additional Fee</th><td><strong>${additional_fee_usd:,.2f} USD</strong></td></tr>
    <tr><th>Timeline Adjustment</th><td><strong>+{timeline_days_added} business day(s)</strong></td></tr>
  </table>
  <h2>5. Client Authorization</h2>
  <p>By signing below or replying &ldquo;Approved&rdquo; in writing, Client authorizes the scope addition, fee, and schedule adjustment specified in Change Order <strong>{e(code)}</strong>.</p>
  <div class="sig-box">
    <div class="sig-line">Client Signature &amp; Date</div>
    <div class="sig-line">Service Provider Signature &amp; Date</div>
  </div>
</body>
</html>
"""
