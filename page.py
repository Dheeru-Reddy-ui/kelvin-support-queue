"""Render the review queue as HTML, for the website and the offline report. All email text is escaped."""
import hashlib
import json
import re
from datetime import datetime
from html import escape
from pathlib import Path

import replies
from triage import APPROVE, OTHER, PERSON, STEP

HERE = Path(__file__).parent
LANES = {
    PERSON: "Needs a person",
    STEP: "Do one thing first, then reply",
    APPROVE: "Reply ready to check",
    OTHER: "Not a customer",
}


def _when(iso):
    t = datetime.fromisoformat(iso)
    return f"{t:%a} {t.day} {t:%b}, {t:%H:%M}"


def _ticket(row):
    if not row:
        return ""
    visit = "no visit date"
    if row.get("visit_date"):
        d = datetime.fromisoformat(row["visit_date"])
        visit = f"{replies.day(d)}, {replies.slot(row) or 'no time slot'}"
    return (f'<p class="facts"><b>Ticket export:</b> {escape(row["product"])}, '
            f'{escape(row["status"].replace("_", " "))}, {escape(visit)}</p>')


RISK_NAMES = {
    "safety": "Possible danger to people", "conduct": "Complaint about a technician",
    "complaint": "Repeat failure or legal threat", "personal_id": "ID documents or numbers", "refund": "Refund question",
}


def _checks(case):
    """The trail that led to the decision: (state, name, finding). State is ok, stop or skip."""
    text = " ".join(m["subject"] + m["body"] for m in case["messages"])
    kind, row, tickets = case["kind"], case["ticket"], case["case"].startswith("SR-")
    risky, outside = kind in RISK_NAMES, case["lane"] == OTHER
    trail = [("ok", "Private numbers", "ID number removed" if "[ID number removed]" in text else "None found"),
             ("stop", "Risk", RISK_NAMES[kind]) if risky else ("ok", "Risk", "None found")]
    if row:
        stale = kind in ("stale_export", "visit_due", "incomplete_ticket")
        found = f"{row['status'].replace('_', ' ')}"
        if row.get("visit_date"):
            d = datetime.fromisoformat(row["visit_date"])
            found += f", {d:%a} {d.day} {d:%b}"
        trail.append(("stop" if stale else "ok", "Ticket data", found[0].upper() + found[1:]))
    elif outside:
        trail.append(("skip", "Ticket data", "Not needed"))
    else:
        trail.append(("stop", "Ticket data", "More than one ticket" if " + " in case["case"]
                      else "Not found" if tickets else "No ticket number"))
    if case["draft"]:
        trail.append(("ok", "Answer", "In the ticket data" if case["lane"] == APPROVE else "Needs a step from you first"))
    else:
        trail.append(("skip" if outside else "stop", "Answer", "No reply needed" if outside else "No draft offered"))
    return "".join(f'<li class="{state}"><b>{escape(name)}</b> <span>{escape(finding)}</span></li>'
                   for state, name, finding in trail)


def _card(case):
    lane, key = case["lane"], escape(case["case"], quote=True)
    title = key if case["case"][:3] in ("SR-", "KH-") else "No ticket number"
    emails = "".join(
        f'<article><p class="meta">{escape(m["id"])}, {_when(m["received"])}</p>'
        f'<h4>{escape(m["subject"] or "(no subject)")}</h4><p class="body">{escape(m["body"])}</p></article>'
        for m in case["messages"])
    draft = ""
    if case["draft"]:
        rows = case["draft"].count("\n") + 3
        gate = ('<label class="gate"><input type="checkbox" data-gate> I have done this step</label>'
                if lane == STEP else "")
        draft = (f'{gate}<label class="draft">Draft reply<textarea data-draft rows="{rows}">'
                 f'{escape(case["draft"])}</textarea></label>')
        button = f'<button data-do="approved"{" disabled" if lane == STEP else ""}>Approve and copy reply</button>'
    else:
        button = '<button data-do="handled">Mark as handled</button>'
    urgent = '<span class="tag urgent">Urgent</span>' if case["urgent"] else ""
    summary = f'<p class="read">{escape(case["summary"])}</p>' if case["summary"] else ""
    return f"""
<section class="card {'is-urgent' if case['urgent'] else ''}" data-case="{key}" data-lane="{lane}" data-kind="{case['kind']}" data-emails="{' '.join(map(escape, case['message_ids']))}">
  <div class="emails">{emails}</div>
  <div class="work">
    <div class="verdict"><h3>{title}</h3><span class="tag">{LANES[lane]}</span>{urgent}</div>
    {summary}
    <ol class="trail">{_checks(case)}</ol>
    <p>{escape(case['why'])}</p>{_ticket(case['ticket'])}
    <p class="action"><b>{'Before sending' if lane in (STEP, APPROVE) else 'What to do'}</b> {escape(case['action'])}</p>
    {draft}
    <div class="buttons">{button}<button class="quiet" data-do="wrong">Sorted wrongly</button><button class="quiet" data-do="" hidden>Undo</button></div>
    <label class="note" hidden>What should have happened?<input data-note maxlength="300"></label>
    <p class="state" role="status"></p>
  </div>
</section>"""


def _spread(groups):
    """One bar showing how the emails split. SVG, because the site's security policy blocks inline styles."""
    total = sum(n for _, n in groups)
    x, bars = 0.0, ""
    for name, n in groups:
        width = 100 * n / total
        bars += f'<rect class="{name}" x="{x:.2f}" width="{max(width - .4, .4):.2f}" height="10"/>'
        x += width
    return f'<svg class="spread" viewBox="0 0 100 10" preserveAspectRatio="none" aria-hidden="true">{bars}</svg>'


def render_queue(result):
    """The navigation bar and the cases, without the surrounding page."""
    cases = result["cases"]
    groups = [("Urgent", "Work these first", "urgent", [c for c in cases if c["urgent"]])]
    groups += [(name, "", lane, [c for c in cases if c["lane"] == lane and not c["urgent"]]) for lane, name in LANES.items()]
    nav, body, split = "", "", []
    for i, (name, hint, colour, items) in enumerate(groups):
        if not items:
            continue
        emails = sum(len(c["message_ids"]) for c in items)
        split.append((colour, emails))
        nav += f'<a href="#g{i}" class="{colour}"><b>{len(items)}</b> {name}</a>'
        body += (f'<h2 class="group" id="g{i}">{name} <small>{len(items)} case{"s" * (len(items) != 1)}, '
                 f'{emails} email{"s" * (emails != 1)}{". " + hint if hint else ""}</small></h2>'
                 + "".join(map(_card, items)))
    warning = "" if result["export_is_fresh"] else (
        '<p class="warning">The ticket export is more than 24 hours old (or dated after these emails). '
        'Replies that depend on it have been withheld.</p>')
    return (f'<nav class="bar" aria-label="Queue sections"><div>{_spread(split)}{nav}<span class="right">'
            '<span id="progress" role="status"></span><button class="quiet" id="download">Download review log</button>'
            f'</span></div></nav><main>{warning}{body}<p class="end"></p></main>')


def run_id(result):
    """Changes whenever the emails or decisions change, so saved review marks never land on the wrong case."""
    return hashlib.sha256(json.dumps(result, sort_keys=True).encode()).hexdigest()[:16]


def render(result):
    """The offline report: one file that works without a server."""
    cases = result["cases"]
    page = (HERE / "page_template.html").read_text(encoding="utf-8")
    for slot, value in {
        # One file has no fonts beside it, so the report falls back to system fonts.
        "{{CSS}}": re.sub(r"@font-face.*\n", "", (HERE / "public" / "style.css").read_text(encoding="utf-8")),
        "{{JS}}": (HERE / "public" / "review.js").read_text(encoding="utf-8"),
        "{{COUNT}}": str(sum(len(c["message_ids"]) for c in cases)), "{{CASES}}": str(len(cases)),
        "{{AS_OF}}": _when(result["as_of"]), "{{EXPORTED}}": _when(result["exported_at"]), "{{RUN}}": run_id(result),
        "{{QUEUE}}": render_queue(result),  # last, so text inside an email can never be treated as a slot
    }.items():
        page = page.replace(slot, value)
    return page
