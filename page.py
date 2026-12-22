"""Render the review queue as HTML, for the website and the offline report. All email text is escaped."""
import hashlib
import json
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


def _reading(case):
    return f'<p class="read"><b>In short:</b> {escape(case["summary"])}</p>' if case["summary"] else ""


def _card(case):
    lane, key = case["lane"], escape(case["case"], quote=True)
    emails = "".join(
        f'<article><p class="meta">{escape(m["id"])} · {_when(m["received"])}</p>'
        f'<h3>{escape(m["subject"] or "(no subject)")}</h3><p class="body">{escape(m["body"])}</p></article>'
        for m in case["messages"])
    draft = ""
    if case["draft"]:
        rows = case["draft"].count("\n") + 4
        gate = ('<label class="gate"><input type="checkbox" data-gate> I have done this step</label>'
                if lane == STEP else "")
        draft = (f'{gate}<label class="draft">Draft reply<textarea data-draft rows="{rows}">'
                 f'{escape(case["draft"])}</textarea></label>')
        button = f'<button data-do="approved"{" disabled" if lane == STEP else ""}>Approve and copy reply</button>'
    else:
        button = '<button data-do="handled">Mark as handled</button>'
    urgent = '<span class="urgent">Urgent</span>' if case["urgent"] else ""
    return f"""
<section class="card" data-case="{key}" data-lane="{lane}" data-kind="{case['kind']}" data-emails="{' '.join(map(escape, case['message_ids']))}">
  <div class="emails">{emails}</div>
  <div class="work">
    <h2>{key} {urgent}</h2>
    {_reading(case)}<p>{escape(case['why'])}</p>{_ticket(case['ticket'])}
    <p class="action"><b>{'Before sending' if lane in (STEP, APPROVE) else 'What to do'}:</b> {escape(case['action'])}</p>
    {draft}
    <div class="buttons">{button}<button class="quiet" data-do="wrong">Sorted wrongly</button><button class="quiet" data-do="" hidden>Undo</button></div>
    <label class="note" hidden>What should have happened?<input data-note maxlength="300"></label>
    <p class="state" role="status"></p>
  </div>
</section>"""


def render_queue(result):
    """The navigation bar and the cases, without the surrounding page."""
    cases = result["cases"]
    groups = [("Urgent", "Work these first", [c for c in cases if c["urgent"]])]
    groups += [(name, "", [c for c in cases if c["lane"] == lane and not c["urgent"]]) for lane, name in LANES.items()]
    nav, body = "", ""
    for i, (name, hint, items) in enumerate(groups):
        if not items:
            continue
        emails = sum(len(c["message_ids"]) for c in items)
        nav += f'<a href="#g{i}"><b>{len(items)}</b> {name}</a>'
        body += (f'<h2 class="group" id="g{i}">{name} <small>{len(items)} case{"s" * (len(items) != 1)}, '
                 f'{emails} email{"s" * (emails != 1)}{". " + hint if hint else ""}</small></h2>'
                 + "".join(map(_card, items)))
    warning = "" if result["export_is_fresh"] else (
        '<p class="warning">The ticket export is more than 24 hours old (or dated after these emails). '
        'Replies that depend on it have been withheld.</p>')
    return (f'<nav class="bar" aria-label="Queue sections"><div>{nav}<span class="right">'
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
        "{{CSS}}": (HERE / "public" / "style.css").read_text(encoding="utf-8"),
        "{{JS}}": (HERE / "public" / "review.js").read_text(encoding="utf-8"),
        "{{COUNT}}": str(sum(len(c["message_ids"]) for c in cases)), "{{CASES}}": str(len(cases)),
        "{{AS_OF}}": _when(result["as_of"]), "{{EXPORTED}}": _when(result["exported_at"]), "{{RUN}}": run_id(result),
        "{{QUEUE}}": render_queue(result),  # last, so text inside an email can never be treated as a slot
    }.items():
        page = page.replace(slot, value)
    return page
