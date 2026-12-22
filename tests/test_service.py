"""The website's API: bad input gets a clear message, and the model can never add a risk."""
import http.client
import json
import sys
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import model  # noqa: E402
import service  # noqa: E402
from serve import Local  # noqa: E402

PLAIN = {"intent": "visit_status", "asks_more": False, "danger": False, "staff_conduct": False, "escalation": False,
         "hinglish": False, "summary": "Asks for the visit date."}


def http_error(code, wait):
    return urllib.error.HTTPError("u", code, "", {"retry-after": wait}, None)


def ask(body, now="2026-12-11T15:00", **label):
    """Sort one email, with a stand-in model that returns the given labels."""
    read = lambda messages: {m["id"]: {**PLAIN, **label} for m in messages}  # noqa: E731
    return service.handle({"emails": [{"body": body}], "now": now}, read)["html"]


class ModelLimits(unittest.TestCase):
    def test_model_lets_an_unusually_worded_status_question_through(self):
        self.assertIn("Saturday 12 December, 2 pm to 5 pm", ask("Might you enlighten me regarding SR-40087?"))

    def test_model_cannot_unlock_a_draft_that_a_rule_blocks(self):
        for body in ("SR-40087 is sparking", "Refund me, SR-40087", "SR-40087 at 12 MG Road", "SR-40160?",
                     "SR-40112?", "SR-40087 and SR-40099?", "Aadhaar 4521 8890 1234 SR-40087", "See you in consumer court SR-40087"):
            with self.subTest(body):
                self.assertNotIn("data-draft", ask(body))

    def test_any_warning_from_the_model_stops_a_plain_looking_email(self):
        for label in ({"danger": True}, {"staff_conduct": True}, {"escalation": True},
                      {"intent": "refund"}, {"intent": "reschedule"}, {"intent": "cancel"}):
            with self.subTest(label):
                self.assertNotIn("data-draft", ask("SR-40087 status please", **label))

    def test_model_must_be_sure_when_the_wording_is_unfamiliar(self):
        for label in ({"asks_more": True}, {"intent": "other_customer"}, {"intent": "supplier"}):
            with self.subTest(label):
                self.assertNotIn("data-draft", ask("Might you enlighten me regarding SR-40087?", **label))

    def test_model_never_sees_personal_numbers_and_its_summary_is_escaped(self):
        self.assertEqual(model.private("Call +91 90000 11223 or a.b@x.co.in"), "Call [phone] or [email]")
        seen = []
        service.handle({"emails": [{"body": "4521 8890 1234 SR-40087"}]}, lambda ms: seen.extend(m["body"] for m in ms) or {})
        self.assertEqual(seen, ["[ID number removed] SR-40087"])
        self.assertIn("&lt;b&gt;", ask("SR-40087 status", summary="<b>x</b>"))

    def test_broken_model_answers_fall_back_to_the_rules(self):
        good = {"id": "e0", **PLAIN}
        for content, expected in ((json.dumps({"emails": [good]}), 1), ("not json", 0), ("{}", 0),
                                  (json.dumps({"emails": [{**good, "intent": "send_money"}]}), 0),
                                  (json.dumps({"emails": [{**good, "danger": "no"}]}), 0)):
            reply = mock.MagicMock()
            reply.__enter__.return_value.read.return_value = json.dumps({"choices": [{"message": {"content": content}}]}).encode()
            with self.subTest(content), mock.patch("urllib.request.urlopen", return_value=reply), mock.patch("builtins.print"), \
                    mock.patch.dict("os.environ", {"MODEL_API_KEY": "test"}):
                model._cache.clear()
                self.assertEqual(len(model.read([{"id": "m1", "subject": "", "body": "x"}])), expected)

    def test_private_details_never_leave_for_the_model(self):
        private = ("4521 8890 1234", "98765 43210", "+91-9876543210", "asha@example.com")
        with mock.patch("urllib.request.urlopen", side_effect=TimeoutError()) as sent, mock.patch("builtins.print"), \
                mock.patch.dict("os.environ", {"MODEL_API_KEY": "test"}):
            model._cache.clear()
            service.handle({"emails": [{"subject": " ".join(private), "body": "Reach me: " + ", ".join(private)}],
                            "now": "2026-12-11T15:00:00+05:30"}, model.read)
        request = json.loads(sent.call_args.args[0].data)["messages"][-1]["content"]
        self.assertIn("Reach me", request)
        for detail in private:
            self.assertNotIn(detail, request)

    def test_no_model_failure_can_stop_the_queue(self):
        empty = mock.MagicMock()
        empty.__enter__.return_value.read.return_value = b'{"choices": [{"message": {"content": null}}]}'
        for failure in (TimeoutError(), ConnectionResetError(), http.client.IncompleteRead(b""), http_error(429, "soon"),
                        http_error(500, None), http_error(401, None), RuntimeError(), empty):
            calls = {"return_value": failure} if failure is empty else {"side_effect": failure}
            with self.subTest(repr(failure)), mock.patch("urllib.request.urlopen", **calls), mock.patch("time.sleep"), \
                    mock.patch("builtins.print"), mock.patch.dict("os.environ", {"MODEL_API_KEY": "test"}):
                model._cache.clear()
                reply = service.handle({"sample": True}, model.read)
                self.assertEqual((reply["labelled"], reply["cases"]), (0, 21))


class Website(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.env = mock.patch.dict("os.environ")  # never call a real model from the tests
        cls.env.start()
        import os
        os.environ.pop("MODEL_API_KEY", None)
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Local)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.env.stop()

    def setUp(self):
        service._hits.clear()

    def post(self, data):
        body = data if isinstance(data, bytes) else json.dumps(data).encode()
        try:
            with urllib.request.urlopen(urllib.request.Request(self.url + "/api/sort", body)) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            return e.code, json.load(e)

    def test_page_sample_and_tickets_load(self):
        with urllib.request.urlopen(self.url + "/") as r:
            self.assertIn(b"Kelvin support inbox sorter", r.read())
        with urllib.request.urlopen(self.url + "/api/sort") as r:
            self.assertEqual(len(json.load(r)["tickets"]), 13)
        status, data = self.post({"sample": True})
        self.assertEqual((status, data["emails"], data["cases"]), (200, 24, 21))

    def test_bad_input_gets_a_message_a_person_can_act_on(self):
        email = {"body": "SR-40087 status"}
        for data, expected in (
            (b"not json", "right format"), ([], "right format"), ({}, "no emails"), ({"emails": [{}]}, "has no text"),
            ({"emails": [email] * 41}, "up to 40"), ({"emails": [{"body": "x" * 5000}]}, "too long"),
            ({"emails": [{**email, "id": "a"}] * 2}, "share the id"), ({"emails": [email], "now": "soon"}, "not a date"),
            ({"inbox_file": {"text": ""}}, "empty"), ({"inbox_file": {"text": "{oops"}}, "not valid JSON"),
            ({"emails": [email], "tickets_file": {"text": "ticket,product\nSR-1,AC"}}, 'needs a "ticket" and a "status"'),
            ({"emails": [email], "tickets_file": {"text": "ticket,status,visit_date\nSR-1,open,tomorrow"}}, "not a date"),
        ):
            with self.subTest(expected):
                service._hits.clear()
                status, reply = self.post(data)
                self.assertEqual(status, 400)
                self.assertIn(expected, reply["error"])

    def test_own_csv_files_work(self):
        status, data = self.post({
            "inbox_file": {"text": "subject,body,received\nVisit,when is SR-50001,2027-01-05T10:00\n"},
            "tickets_file": {"text": "ticket,product,status,visit_date,slot\nsr-50001,Refrigerator,Scheduled,2027-01-07,09:00 - 12:00\n"}})
        self.assertEqual(status, 200, data)
        self.assertIn("refrigerator (SR-50001) is booked for Thursday 7 January, 9 am to 12 pm", data["html"])

    def test_missing_subject_does_not_cost_the_customer_a_draft(self):
        status, data = self.post({"emails": [{"body": "SR-40133 kab hoga please batao"}]})
        self.assertIn("data-draft", data["html"])
        self.assertIn("(no subject)", data["html"])

    def test_too_many_runs_are_refused_politely(self):
        with mock.patch.object(service, "PER_MINUTE", 3):
            codes = [self.post({"emails": [{"body": "hi"}]})[0] for _ in range(4)]
        self.assertEqual(codes, [200, 200, 200, 429])


if __name__ == "__main__":
    unittest.main()
