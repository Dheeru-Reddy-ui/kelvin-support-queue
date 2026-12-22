"""The website's API: check the input, run the queue, return HTML. Emails are never saved or logged."""
import csv
import io
import json
import re
import threading
import time
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler
from pathlib import Path

import model
from page import render_queue, run_id
from triage import triage

IST = timezone(timedelta(hours=5, minutes=30))
SAMPLE = Path(__file__).parent / "data" / "client-inbox.json"
MAX_REQUEST, MAX_EMAILS, MAX_CHARS, MAX_TICKETS = 400_000, 40, 4000, 5000
PER_MINUTE = 40  # requests per visitor, per server instance


class BadInput(ValueError):
    """The message is shown to the visitor as it is."""


def _time(value, what):
    try:
        t = datetime.fromisoformat(str(value).strip())
    except ValueError:
        raise BadInput(f'{what}: "{str(value)[:40]}" is not a date and time we can read. Use 2026-12-11T15:00.') from None
    return t if t.tzinfo else t.replace(tzinfo=IST)


def _parse_file(file, what):
    """Read an uploaded JSON or CSV file."""
    text = str(file.get("text", "")).lstrip("\ufeff")
    if not text.strip():
        raise BadInput(f"The {what} file is empty.")
    if text.lstrip()[0] in "[{":
        try:
            return json.loads(text)
        except json.JSONDecodeError as e:
            raise BadInput(f"The {what} file is not valid JSON (line {e.lineno}).") from None
    rows = [{(k or "").strip().lower(): (v or "").strip() for k, v in row.items() if not isinstance(v, list)}
            for row in csv.DictReader(io.StringIO(text))]
    if not rows:
        raise BadInput(f"The {what} file has no rows under its header.")
    return rows


def _emails(items, now):
    if not isinstance(items, list) or not items:
        raise BadInput("We found no emails. Add at least one.")
    if len(items) > MAX_EMAILS:
        raise BadInput(f"That's {len(items)} emails. This demo takes up to {MAX_EMAILS} at a time.")
    emails, ids = [], set()
    for n, item in enumerate(items, 1):
        if not isinstance(item, dict) or not str(item.get("body") or "").strip():
            raise BadInput(f'Email {n} has no text. Each email needs a "body"; "subject" and "received" are optional.')
        email = {"id": str(item.get("id") or f"m{n:02}")[:20], "subject": str(item.get("subject") or ""),
                 "body": str(item["body"]),
                 "received": _time(item.get("received") or now.isoformat(), f"Email {n}").isoformat()}
        if len(email["subject"]) + len(email["body"]) > MAX_CHARS:
            raise BadInput(f"Email {n} is too long. The limit is {MAX_CHARS} characters.")
        if email["id"] in ids:
            raise BadInput(f'Two emails share the id "{email["id"]}". Each needs its own.')
        ids.add(email["id"])
        emails.append(email)
    return emails


def _export(raw, exported_at):
    rows = raw.get("tickets") if isinstance(raw, dict) else raw
    if isinstance(raw, dict) and raw.get("exported_at"):
        exported_at = raw["exported_at"]
    if not isinstance(rows, list) or not rows:
        raise BadInput("We found no tickets in the ticket file.")
    if len(rows) > MAX_TICKETS:
        raise BadInput(f"The ticket file has {len(rows)} rows. The limit is {MAX_TICKETS}.")
    tickets, seen = [], set()
    for n, row in enumerate(rows, 1):
        if not isinstance(row, dict) or not row.get("ticket") or not row.get("status"):
            raise BadInput(f'Ticket row {n} needs a "ticket" and a "status".')
        ticket = str(row["ticket"]).strip().upper()
        if ticket in seen:
            raise BadInput(f"Ticket {ticket} appears twice, so we can't tell which row is right.")
        seen.add(ticket)
        visit = str(row.get("visit_date") or "").strip() or None
        try:
            if visit:
                visit = date.fromisoformat(visit).isoformat()
        except ValueError:
            raise BadInput(f'Ticket {ticket}: "{visit[:20]}" is not a date. Use 2026-12-12.') from None
        tickets.append({"ticket": ticket, "product": str(row.get("product") or "appliance").strip()[:60],
                        "status": str(row["status"]).strip().lower().replace(" ", "_")[:40], "visit_date": visit,
                        "slot": re.sub(r"\s*[-–]\s*", "-", str(row.get("slot") or "").strip()) or None})
    return {"exported_at": _time(exported_at, "Ticket export time").isoformat(), "tickets": tickets}


def handle(payload, read=None):
    """payload: {emails | sample | inbox_file, tickets_file?, now?} -> the response body."""
    if not isinstance(payload, dict):
        raise BadInput("The request is not in the right format.")
    sample = json.loads(SAMPLE.read_text(encoding="utf-8"))
    now = _time(payload["now"], "Date and time") if payload.get("now") else None
    export = sample["open_tickets_export"]

    if payload.get("sample"):
        source = sample["inbox"]
    elif payload.get("inbox_file"):
        source = _parse_file(payload["inbox_file"], "inbox")
        if isinstance(source, dict):
            export = source.get("open_tickets_export") or export
            source = source.get("inbox")
    else:
        source = payload.get("emails")
    emails = _emails(source, now or datetime.fromisoformat("2026-12-11T15:00:00+05:30"))
    now = now or max(datetime.fromisoformat(e["received"]) for e in emails)
    if payload.get("tickets_file"):
        # A CSV has no export time of its own, so it is treated as exported just now.
        export = _parse_file(payload["tickets_file"], "ticket")
    export = _export(export, now.isoformat())

    result = triage({"inbox": emails, "open_tickets_export": export}, now, read)
    return {"html": render_queue(result), "run": run_id(result), "emails": len(emails), "cases": len(result["cases"]),
            "labelled": result["labelled"], "model": model.model_name() if read else None}


_hits, _lock = {}, threading.Lock()


def _too_many(visitor):
    now = time.monotonic()
    with _lock:
        for key in [k for k, times in _hits.items() if now - times[-1] > 60]:
            del _hits[key]
        recent = [t for t in _hits.get(visitor, []) if now - t < 60]
        if len(recent) >= PER_MINUTE:
            return True
        _hits[visitor] = recent + [now]
        return False


class Handler(BaseHTTPRequestHandler):
    """POST /api/sort. Used by Vercel and by serve.py."""

    def do_POST(self):
        try:
            size = int(self.headers.get("content-length") or 0)
        except ValueError:
            size = 0
        if size > MAX_REQUEST:
            return self.reply(413, {"error": "That's too much data for this demo. Try a smaller file."})
        body = self.rfile.read(size)
        if _too_many(self.headers.get("x-real-ip") or self.client_address[0]):
            return self.reply(429, {"error": "Too many runs in a minute. Wait a moment and try again."})
        try:
            self.reply(200, handle(json.loads(body), model.read if model.configured() else None))
        except BadInput as error:
            self.reply(400, {"error": str(error)})
        except (json.JSONDecodeError, UnicodeDecodeError):
            self.reply(400, {"error": "The request is not in the right format."})
        except Exception as error:  # the visitor gets a plain message; the log gets the type, never the email
            print(f"unexpected error: {type(error).__name__}")
            self.reply(500, {"error": "Something went wrong on our side. Try again."})

    def do_GET(self):
        """The sample tickets, so the page can show which ticket numbers to try."""
        self.reply(200, json.loads(SAMPLE.read_text(encoding="utf-8"))["open_tickets_export"])

    def reply(self, status, data):
        body = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("content-type", "application/json; charset=utf-8")
        self.send_header("cache-control", "no-store")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
