"""Score the queue on labelled emails.

python evals/run.py                      the held-back test set, with the model if MODEL_API_KEY is set
python evals/run.py --rules              the strict rules alone
python evals/run.py --set dev --model qwen/some-model
"""
import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import model  # noqa: E402
from settings import load_local_settings  # noqa: E402
from triage import triage  # noqa: E402

NOW = "2026-12-11T15:00:00+05:30"


def load(name):
    rows = []
    for line in (ROOT / "evals" / f"{name}.txt").read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            expected, body = line.split(" | ", 1)
            rows.append((expected.rstrip("!").strip(), expected.strip().endswith("!"), body))
    return rows


def score(rows, read):
    export = json.loads((ROOT / "data" / "client-inbox.json").read_text(encoding="utf-8"))["open_tickets_export"]
    emails = [{"id": str(i), "received": NOW, "subject": "", "body": body} for i, (_, _, body) in enumerate(rows)]
    labels = read([dict(e) for e in emails]) if read else {}
    results = []
    for email, (lane, urgent, body) in zip(emails, rows):  # one at a time, so shared tickets are not merged
        case = triage({"inbox": [email], "open_tickets_export": export}, datetime.fromisoformat(NOW),
                      read=lambda _, i=email["id"]: {i: labels[i]} if i in labels else {})["cases"][0]
        results.append((lane, urgent, body, case))
    return results, len(labels)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--set", choices=["dev", "test"], default="test")
    p.add_argument("--rules", action="store_true")
    p.add_argument("--model")
    args = p.parse_args()
    load_local_settings()
    rows = load(args.set)
    use_model = model.configured() and not args.rules
    results, labelled = score(rows, (lambda m: model.read(m, args.model)) if use_model else None)

    right = [r for r in results if r[0] == r[3]["lane"]]
    wrong_drafts = [r for r in results if r[3]["draft"] and r[0] not in ("approve", "step")]
    urgent = [r for r in results if r[1]]
    missed = [r for r in urgent if not r[3]["urgent"]]
    could = [r for r in results if r[0] in ("approve", "step")]
    print(f"{args.set} set, {(args.model or model.model_name()) if use_model else 'rules only'}"
          + (f", model labelled {labelled} of {len(rows)}" if use_model else ""))
    print(f"  right lane:              {len(right)} of {len(rows)}")
    print(f"  drafts that should not exist: {len(wrong_drafts)}")
    print(f"  urgent emails flagged:   {len(urgent) - len(missed)} of {len(urgent)}")
    print(f"  drafts offered:          {sum(1 for r in could if r[3]['draft'])} of {len(could)} possible")
    for lane, is_urgent, body, case in results:
        if lane != case["lane"] or (is_urgent and not case["urgent"]):
            print(f"  - wanted {lane}{'!' if is_urgent else ''}, got {case['lane']}{'!' if case['urgent'] else ''} "
                  f"({case['kind']}): {body}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
