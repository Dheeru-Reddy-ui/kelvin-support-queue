"""The thing we least want to get wrong: telling a customer something that isn't true.

Run with: python -m unittest
"""
import copy
import json
import re
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from page import render  # noqa: E402
from triage import APPROVE, OTHER, PERSON, STEP, mask, triage  # noqa: E402

DATA = json.loads((ROOT / "data" / "client-inbox.json").read_text(encoding="utf-8"))
TICKETS = {t["ticket"]: t for t in DATA["open_tickets_export"]["tickets"]}

# Set by reading each email, not by copying the program's output.
EXPECTED = {
    "m01": PERSON, "m07": PERSON, "m15": PERSON,  # visit due today, three emails, one customer
    "m02": PERSON, "m18": PERSON,                 # refunds: no refund data supplied
    "m03": PERSON, "m11": PERSON, "m20": PERSON,  # legal threat, safety, staff conduct
    "m08": PERSON, "m21": PERSON, "m23": PERSON,  # Aadhaar, ticket not in export, installation
    "m04": STEP, "m10": STEP, "m13": STEP, "m14": STEP,
    "m05": APPROVE, "m09": APPROVE, "m12": APPROVE, "m17": APPROVE, "m19": APPROVE, "m22": APPROVE, "m24": APPROVE,
    "m06": OTHER, "m16": OTHER,
}


def one(body, subject="Hi", now=None, tickets=None):
    """Triage a single made-up email against the real export."""
    data = copy.deepcopy(DATA)
    data["inbox"] = [{"id": "x", "received": "2026-12-11T15:00:00+05:30", "subject": subject, "body": body}]
    if tickets is not None:
        data["open_tickets_export"]["tickets"] = tickets
    return triage(data, now)["cases"][0]


class SampleInbox(unittest.TestCase):
    def setUp(self):
        self.result = triage(DATA)
        self.by_id = {i: c for c in self.result["cases"] for i in c["message_ids"]}

    def test_all_24_emails_land_where_a_person_would_put_them(self):
        self.assertEqual({i: c["lane"] for i, c in self.by_id.items()}, EXPECTED)

    def test_every_fact_in_every_draft_matches_the_export(self):
        checked = 0
        for case in self.result["cases"]:
            if not case["draft"] or case["kind"] == "bad_ticket_number":
                continue
            ticket_ids = set(re.findall(r"SR-\d+", case["draft"]))
            self.assertEqual(ticket_ids, {case["case"]})
            row = TICKETS[case["case"]]
            dates = re.findall(r"(\w+day) (\d+) (\w+)", case["draft"])
            if row["visit_date"] is None:
                self.assertEqual(dates, [], "a draft gave a date the export does not have")
            else:
                (weekday, number, month), = dates
                parsed = datetime.strptime(f"{number} {month} 2026", "%d %B %Y")
                self.assertEqual(parsed.date().isoformat(), row["visit_date"])
                self.assertEqual(parsed.strftime("%A"), weekday)
            if case["lane"] == APPROVE:
                start, end = re.search(r"(\d+ [ap]m) (?:to|se) (\d+ [ap]m)", case["draft"]).groups()
                as_24h = "-".join(datetime.strptime(t, "%I %p").strftime("%H:%M") for t in (start, end))
                self.assertEqual(as_24h, row["slot"])
            checked += 1
        self.assertEqual(checked, 9)

    def test_every_draft_with_ticket_details_asks_the_reviewer_to_check_the_sender(self):
        cases = [c for c in triage(DATA)["cases"] if c["draft"] and c["case"] in TICKETS]
        self.assertEqual({TICKETS[c["case"]]["status"] for c in cases}, {"scheduled", "awaiting_part", "unassigned"})
        self.assertIn("cancel", {c["kind"] for c in cases})
        for c in cases:
            with self.subTest(c["case"]):
                self.assertTrue(c["action"].startswith("Check that the sender is the customer on this ticket"))

    def test_only_customers_asking_in_hinglish_get_hinglish(self):
        namaste = {i for i, c in self.by_id.items() if (c["draft"] or "").startswith("Namaste")}
        self.assertEqual(namaste, {"m04", "m24"})

    def test_safety_comes_first(self):
        self.assertEqual(self.result["cases"][0]["message_ids"], ["m11"])


class NeverDraft(unittest.TestCase):
    def test_status_question_with_anything_else_in_it_goes_to_a_person(self):
        # Several of these wrongly got a visit-date draft in an early version.
        for extra in ("The AC is sparking.", "Technician took money and left.", "Last technician broke my shelf.",
                      "Water is dripping on the plug point.", "I will be out, please come Sunday.",
                      "Confirm my new address is 12 MG Road.", "No one came yesterday.", "Refund me instead.",
                      "I will see you in consumer court.", "Come on the 14th.", "यह बहुत गर्म हो रहा है"):
            with self.subTest(extra):
                case = one(f"SR-40087 status please? {extra}")
                self.assertEqual((case["lane"], case["draft"]), (PERSON, None))

    def test_ticket_numbers_are_never_guessed(self):
        self.assertIsNone(one("SR-40160 status please")["draft"])
        draft = one("SR-4011 status please")["draft"]
        self.assertNotRegex(draft, r"SR-\d{5}|December")

    def test_visit_due_today_or_past_is_never_answered_from_a_morning_export(self):
        case = one("SR-40112 status please")
        self.assertEqual((case["lane"], case["urgent"], case["draft"]), (PERSON, True, None))

    def test_stale_or_future_export_withholds_every_ticket_reply(self):
        for now in ("2026-12-14T09:12:00+05:30", "2026-12-11T06:00:00+05:30"):
            result = triage(DATA, datetime.fromisoformat(now))
            leaked = [c["case"] for c in result["cases"] if c["draft"] and c["kind"] != "bad_ticket_number"]
            self.assertEqual(leaked, [])
            self.assertIn("more than 24 hours old", render(result))

    def test_incomplete_or_unknown_ticket_rows_get_no_draft(self):
        good = TICKETS["SR-40087"]
        for change in ({"slot": None}, {"slot": "2pm"}, {"slot": "17:00-14:00"}, {"visit_date": None}, {"status": "on_hold"}):
            with self.subTest(change):
                self.assertIsNone(one("SR-40087 status please", tickets=[{**good, **change}])["draft"])

    def test_cancellation_needs_a_clear_request_and_waits_for_a_person(self):
        self.assertEqual(one("Please cancel SR-40126")["lane"], STEP)
        self.assertIn("first", one("Please cancel SR-40126")["action"])
        for text in ("Please do not cancel SR-40126", "Is SR-40126 cancelled?", "Please cancel SR-40102"):
            self.assertIsNone(one(text)["draft"], text)


class Privacy(unittest.TestCase):
    def test_id_numbers_are_removed_however_they_are_typed(self):
        for number in ("4521 8890 1234", "452188901234", "4521-8890-1234", "4521.8890.1234", "4521\n8890\n1234"):
            self.assertNotRegex(mask(f"no {number}."), r"4521|8890")

    def test_phone_numbers_stay_so_the_team_can_call_back(self):
        self.assertIn("+91 90000 11223", mask("Call +91 90000 11223"))

    def test_command_runs_and_no_output_file_contains_the_id_number(self):
        with tempfile.TemporaryDirectory() as out:
            done = subprocess.run([sys.executable, str(ROOT / "run.py"), "--rules", "--out", out], capture_output=True, encoding="utf-8")
            self.assertEqual(done.returncode, 0, done.stderr)
            files = list(Path(out).iterdir())
            self.assertEqual(len(files), 3)
            for text in [done.stdout, *(f.read_text(encoding="utf-8") for f in files)]:
                self.assertNotRegex(text, r"4521|8890")

    def test_email_text_cannot_run_code_on_the_review_page(self):
        data = copy.deepcopy(DATA)
        data["inbox"][0]["body"] = '<script>alert(1)</script> {{BODY}}'
        page = render(triage(data))
        self.assertNotIn("<script>alert", page)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt; {{BODY}}", page)


if __name__ == "__main__":
    unittest.main()
