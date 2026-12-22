"""Decide what may happen to each email. Nothing is sent.

The rule everything here follows: a reply is drafted only when the ticket export
states the answer. If anything is uncertain, the email goes to a person with a reason.

A model can label the emails first (see model.py). Its labels can send an email to a person, or let an
unusually worded status question through. They cannot override a risk rule or supply a fact.
"""
import re
from datetime import date, datetime, timedelta

import replies

# Lanes, in the order the team should work them.
PERSON = "person"    # a person handles it; no draft is offered
STEP = "step"        # a person must do something first; any draft waits for that
APPROVE = "approve"  # the export fully answers it; read the draft and approve
OTHER = "other"      # not a customer request

MAX_EXPORT_AGE = timedelta(hours=24)

AADHAAR = re.compile(r"(?<![\d+])\d{4}[\s.-]?\d{4}[\s.-]?\d{4}(?!\d)")
TICKET = re.compile(r"\bSR[\s\-–:.#]*(?:no\.?|number)?[\s\-–:.#]*(\d+)", re.I)
ORDER = re.compile(r"\bKH[\s-]*(\d+)", re.I)

# Checked top to bottom, so the riskiest reading of an email always wins.
# (kind, urgent, pattern, why, what to do)
RISKS = [
    ("safety", True,
     r"burn(?:ing|t)|smok(?:e|ing)|spark|on fire|caught fire|electric shock|got a shock|gas leak|explo|"
     r"\bmcb\b|tripp(?:ed|ing)|plug point|current lag|is it safe|jal (?:gay|rah)|dhua|aag lag",
     "Possible safety hazard.",
     "Call the customer now. Ask them to keep the appliance unplugged and unused, then book a technician. "
     "Do not tell them by email that it is safe."),
    ("conduct", True,
     r"\brude\b|misbehav|abus|bribe|harass|threaten|extra (?:in )?cash|in cash|asked for (?:₹|rs|money)|took .{0,10}money|stole",
     "Complaint about a technician's behaviour or a request for cash.",
     "Pass to the technician's manager today. Call the customer, note what was paid and to whom, and confirm "
     "your policy on cash before replying."),
    ("complaint", True,
     r"consumer (?:forum|court)|lawyer|legal (?:action|notice)|police|(?:third|fourth|3rd|4th) (?:visit|time)|"
     r"\bagain and again\b",
     "Repeat failure or a threat of legal action.",
     "A senior team member should call today with a firm plan for the repair. Do not promise compensation by email."),
    ("personal_id", False,
     r"aadha+r|\bpan (?:card|no|number)|passport|bank account|\bcvv\b|\[ID number removed\]",
     "Contains identity documents or numbers.",
     "Handle in the document system, not by email. Check whether an ID is really needed for this claim, "
     "and remove the ID from the mailbox under your retention policy."),
    ("refund", False,
     r"refund|money back|paisa wapas|paise wapas",
     "Refund question. We were not given any order or refund data.",
     "Look up the order and reply with the actual refund status. Do not quote a date you have not seen."),
]

SUPPLIER = r"\binvoice\b.*\b(?:overdue|arrange payment|payment reminder)|payment reminder"
SALES = r"(?:15|20|30) minutes to show|would love .{0,40}\bshow you|book a demo|used by \d+\+? brands"
CANCEL = r"\bcancel"
RESCHEDULE = r"resched|postpone|change (?:the |my )?(?:date|time|slot|visit)|another (?:day|date)"
INSTALL = r"\binstall"
STATUS = (r"\bstatus\b|\bwhen\b|\bwhat (?:time|date|day)\b|\bany update|\bconfirm|\bwhere is my technician|\bstill nobody\b|"
          r"\btomorrow or not\b|\bvisit\?|\bkab\b")
CANCEL_REQUEST = r"\b(?:please|pls|kindly|want to|like to) cancel\b|\bcancel (?:my|the|this|sr)\b"
# The model may not decide this alone: the email itself must talk about cancelling or not needing the visit.
CANCEL_WORDS = CANCEL + r"|no longer (?:need|want|require)|(?:not|n['’]?t) (?:need|want|require)|withdraw|\bdrop (?:my|the|this)|zaroorat nahi"
NEGATED = r"(?:\bnot|n['’]?t|\bnever|\bmat|\bwithout)\W+(?:\w+\W+){0,2}cancel|cancel\w*\W+(?:mat|nahi)\b"

# Unless the model vouches for it, a visit-date reply is drafted only if every word is on this list. Listing the bad
# phrases instead does not work: there is always one more ("technician took money and left").
# A word we did not think of costs a person a minute. It cannot cause a wrong reply.
PLAIN_STATUS_WORDS = set("""
    hi hello dear team sir madam please pls kindly thanks thank you regards
    a an the my our your me i we it he she this that there is are was be will would can could do has have
    of on for to in at from and or not any again re
    status update when what where which date day time slot visit visiting come coming happen
    today tomorrow scheduled schedule booked booking confirm confirmed confirmation expected
    tell share know let send service request ticket sr no number technician engineer repair appointment needed need
    ac split fridge refrigerator microwave washer washing machine dishwasher chimney water purifier geyser
    take leave work
    kab kal aaj aayega aayegi aayenge hoga hogi hai hain batao bata do dijiye bhaiya bhai ji mera meri mere
    ka ki ke se wait kar rahe raha rahi hum main
""".split())
HINGLISH = re.compile(r"\b(kab|kal|mera|meri|hai|hain|nahi|bhaiya|aayega|batao|hoga|rahe|kya)\b", re.I)


def mask(text):
    """Remove Aadhaar-shaped numbers. Runs before anything else sees the text."""
    return AADHAAR.sub("[ID number removed]", text)


def has(pattern, text):
    return re.search(pattern, text, re.I | re.S) is not None


def _case_key(message):
    text = f"{message['subject']} {message['body']}"
    tickets = sorted({f"SR-{n}" for n in TICKET.findall(text)})
    orders = sorted({f"KH-{n}" for n in ORDER.findall(text)})
    refs = tickets or orders
    return (" + ".join(refs) if refs else f"No reference ({message['id']})"), tickets


FLAG_FOR = {"safety": "danger", "conduct": "staff_conduct", "complaint": "escalation"}
NOT_CUSTOMER = {
    "supplier": ("From a supplier, not a customer.",
                 "Forward to accounts. Check the invoice and bank details against your records before paying."),
    "sales_pitch": ("Sales pitch, not a customer.", "Archive. No reply needed."),
    "other_business": ("Not from a customer.", "Forward to the right team."),
}


CHECK_SENDER = "Check that the sender is the customer on this ticket"


def _decide(messages, tickets, export, now, export_is_fresh, labels):
    """Return the decision for one case (all emails about the same ticket).

    `labels` holds the model's labels for these emails, or is empty if it did not label all of them.
    """
    text = "\n".join(f"{m['subject']}\n{m['body']}" for m in messages)
    intents = {label["intent"] for label in labels}

    def out(lane, kind, why, action, urgent=False, draft=None):
        return dict(lane=lane, kind=kind, why=why, action=action, urgent=urgent, draft=draft)

    # 1. Risk first. Either the rules or the model can raise it, and neither can overrule the other.
    # Even one risky email in a thread stops any draft for the whole thread.
    row = export.get(tickets[0]) if len(tickets) == 1 else None
    visit = date.fromisoformat(row["visit_date"]) if row and row.get("visit_date") else None
    visit_due = bool(row and export_is_fresh and row["status"] == "scheduled" and visit and visit <= now.date())
    for kind, urgent, pattern, why, action in RISKS:
        flagged = any(label.get(FLAG_FOR.get(kind)) for label in labels) or kind in intents
        if kind == "complaint" and visit_due:
            flagged = False  # someone chasing today's visit is handled in step 5, which is just as urgent
        if flagged or has(pattern, text):
            return out(PERSON, kind, why, action, urgent)

    # 2. Mail that is not from a customer.
    if not tickets:
        kind = (next(iter(intents)) if len(intents) == 1 else None) if labels else (
            "supplier" if has(SUPPLIER, text) else "sales_pitch" if has(SALES, text) else None)
        if kind in NOT_CUSTOMER:
            return out(OTHER, kind, *NOT_CUSTOMER[kind])

    # 3. Things we can't read reliably or have no data for.
    if any(c.isalpha() and ord(c) > 0x24F for c in text):
        return out(PERSON, "language", "Written in a script this version does not read.",
                   "Pass to someone who reads the language.")
    if len(tickets) > 1:
        return out(PERSON, "several_tickets", "Mentions more than one ticket.",
                   "Check each ticket and send one reply.")
    if not tickets and (has(INSTALL, text) or "installation" in intents):
        return out(PERSON, "installation", "New installation request. We were not given your booking steps.",
                   "Book it or send your booking steps. If you share the standard steps, this can become a draft.")
    if not tickets:
        return out(PERSON, "unclear", "No ticket number, so there is nothing to look up.", "Read and reply.")

    ticket_id = tickets[0]
    hinglish = (all(label["hinglish"] for label in labels) if labels
                else len(set(w.lower() for w in HINGLISH.findall(text))) >= 2)

    # 4. Ticket number problems. Never guess which ticket the customer meant.
    if not re.fullmatch(r"SR-\d{5}", ticket_id):
        return out(STEP, "bad_ticket_number",
                   f"{ticket_id} is not a valid ticket number (they have five digits).",
                   "Search for the customer by email address. Send this only if you cannot find them.",
                   draft=replies.ask_for_ticket(ticket_id))
    if row is None:
        return out(PERSON, "ticket_not_found",
                   f"{ticket_id} is not in the export. It may be newer than the export, closed, or mistyped.",
                   "Look it up in the live system. Do not tell the customer it does not exist.")
    if not export_is_fresh:
        return out(PERSON, "stale_export", "The ticket export is more than 24 hours old, so its dates can't be trusted.",
                   "Load a fresh export and run again, or check the live system.")

    # 5. The visit is due today or already past. The customer is waiting, and the export can't say what happened.
    if visit_due:
        asked = f"They have written {len(messages)} times. " if len(messages) > 1 else ""
        when = "today" if visit == now.date() else replies.day(visit)
        return out(PERSON, "visit_due",
                   f"{asked}The visit was booked for {when}, {replies.slot(row) or 'no time slot given'}. The export "
                   "cannot show whether the technician is on the way, late or finished.",
                   "Phone the technician or dispatch, then call the customer once.", urgent=True)

    # 6. Changes to a booking. A person makes the change before the customer is told.
    if has(RESCHEDULE, text) or "reschedule" in intents:
        return out(PERSON, "reschedule", "Wants to change a visit.", "Rebook in the live system, then reply.")
    simple = all(not label["asks_more"] for label in labels)
    if has(CANCEL, text) or "cancel" in intents:
        clear = (intents == {"cancel"} and simple and has(CANCEL_WORDS, text) if labels
                 else has(CANCEL_REQUEST, text))
        if row["status"] != "scheduled" or not visit or has(NEGATED, text) or not clear:
            return out(PERSON, "cancel", "Mentions cancelling, but it is not a clear request to cancel a booked visit.",
                       "Check the ticket, then reply.")
        return out(STEP, "cancel", f"Wants to cancel. A technician is still booked for {replies.day(visit)}.",
                   f"{CHECK_SENDER}. Cancel {ticket_id} in the live system first, so no one is sent out. Then send this.",
                   urgent=visit <= now.date() + timedelta(days=1), draft=replies.cancelled(row, visit))

    # 7. "When is my visit?" The only question the export can answer.
    # Leftover numbers are never plain: "SR-40087, come on the 14th", "my address is now 12 MG Road".
    rest = TICKET.sub(" ", text).lower().replace("’", "'")
    words = re.findall(r"\d+|[^\W\d_]+(?:'[^\W\d_]+)?", rest)
    unfamiliar = list(dict.fromkeys(w for w in words if w not in PLAIN_STATUS_WORDS))
    asks_status = all(has(STATUS, f"{m['subject']}\n{m['body']}") for m in messages)

    # Two independent ways to show it is a plain question. Risk flags from either side were handled in step 1.
    plain_words = asks_status and not unfamiliar
    plain_to_model = (bool(labels) and simple and intents == {"visit_status"}
                      and not any(w.isdigit() for w in words))
    if not (plain_words or plain_to_model):
        hint = "" if labels or not unfamiliar else " Words to look at: " + ", ".join(unfamiliar[:6]) + "."
        return out(PERSON, "unclear", "May be more than a simple status question." + hint, "Read and reply.")

    if row["status"] == "scheduled":
        if not visit or not replies.slot(row):
            return out(PERSON, "incomplete_ticket", "Marked scheduled, but the date or time slot is missing.",
                       "Check the live system.")
        return out(APPROVE, "visit_status", "The export shows a future visit with a date and time slot.",
                   f"{CHECK_SENDER}, and that the visit has not changed since the export.",
                   draft=replies.scheduled(row, visit, hinglish))
    if row["status"] == "awaiting_part":
        return out(STEP, "visit_status", "Waiting for a part. The export has no arrival date.",
                   f"{CHECK_SENDER}. Ask the parts team for a date and add it. If there is none yet, send this.",
                   draft=replies.awaiting_part(row, hinglish))
    if row["status"] == "unassigned":
        return out(STEP, "visit_status", "No technician has been assigned and there is no visit date.",
                   f"{CHECK_SENDER}. Assign a technician and send the date instead. Send this only if you cannot "
                   "assign one today.",
                   draft=replies.unassigned(row, hinglish))
    return out(PERSON, "visit_status", f"Ticket status is '{row['status']}', which does not answer the question.",
               "Check the ticket and reply.")


def triage(data, now=None, read=None):
    """Turn the inbox into cases. `now` defaults to the time of the last email, to replay that day.

    `read` is an optional function that labels emails, such as model.read. It only sees masked text.
    """
    inbox = [dict(m, subject=mask(m["subject"]), body=mask(m["body"])) for m in data["inbox"]]
    inbox.sort(key=lambda m: datetime.fromisoformat(m["received"]))
    exported_at = datetime.fromisoformat(data["open_tickets_export"]["exported_at"])
    now = now or datetime.fromisoformat(inbox[-1]["received"])
    fresh = timedelta(0) <= now - exported_at <= MAX_EXPORT_AGE

    rows = data["open_tickets_export"]["tickets"]
    export = {t["ticket"]: t for t in rows}
    if len(export) != len(rows):
        raise ValueError("The export lists the same ticket twice, so we can't tell which row is right.")

    labelled = read(inbox) if read else {}

    grouped = {}
    for m in inbox:
        key, tickets = _case_key(m)
        grouped.setdefault(key, (tickets, []))[1].append(m)

    cases = []
    for key, (tickets, messages) in grouped.items():
        case = dict(case=key, message_ids=[m["id"] for m in messages])
        labels = [labelled[m["id"]] for m in messages if m["id"] in labelled]
        labels = labels if len(labels) == len(messages) else []
        case |= _decide(messages, tickets, export, now, fresh, labels)
        case["read_by"] = "model" if labels else "rules"
        case["summary"] = mask(labels[-1]["summary"])[:200] if labels else None
        case["ticket"] = export.get(tickets[0]) if len(tickets) == 1 else None
        if case["lane"] == PERSON and (case["ticket"] or {}).get("status") == "closed":
            case["why"] += " The export says this ticket is closed, but the customer is still writing about it."
        case["messages"] = messages
        cases.append(case)

    seen = sorted(i for c in cases for i in c["message_ids"])
    if seen != sorted(m["id"] for m in data["inbox"]):
        raise RuntimeError("An email was lost or counted twice.")

    order = [PERSON, STEP, APPROVE, OTHER]
    cases.sort(key=lambda c: (c["kind"] != "safety", not c["urgent"], order.index(c["lane"])))
    return dict(as_of=now.isoformat(), exported_at=exported_at.isoformat(), export_is_fresh=fresh,
                labelled=len(labelled), cases=cases)
