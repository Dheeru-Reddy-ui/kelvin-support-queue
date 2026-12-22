"""Usage: python run.py [inbox.json] [--now 2026-12-11T17:00:00+05:30]"""
import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

import model
from page import LANES, render
from settings import load_local_settings
from triage import triage

HERE = Path(__file__).parent


def aware_time(text):
    t = datetime.fromisoformat(text)
    if t.tzinfo is None:
        raise argparse.ArgumentTypeError("include the time zone, for example 2026-12-11T17:00:00+05:30")
    return t


def as_text(result):
    """The same decisions as the web page, in plain text, one block per case."""
    lines = []
    for c in result["cases"]:
        lines += [f"## {c['case']}  ({', '.join(c['message_ids'])})",
                  f"{'URGENT. ' if c['urgent'] else ''}{LANES[c['lane']]}", "",
                  f"- Why: {c['why']}", f"- Do: {c['action']}", ""]
        if c["draft"]:
            lines += ["Draft reply:", "", *[f"> {line}".rstrip() for line in c["draft"].splitlines()], ""]
    return "\n".join(["# Review queue, all emails", "", *lines])


def main():
    parser = argparse.ArgumentParser(description="Sort a support inbox into a review queue. Sends nothing.")
    parser.add_argument("inbox", nargs="?", default=HERE / "data" / "client-inbox.json")
    parser.add_argument("--now", type=aware_time, help="pretend it is this time (default: time of the last email)")
    parser.add_argument("--out", type=Path, default=HERE / "output")
    parser.add_argument("--rules", action="store_true", help="use the strict rules only, even if a model is set up")
    args = parser.parse_args()
    load_local_settings()
    read = model.read if model.configured() and not args.rules else None

    result = triage(json.loads(Path(args.inbox).read_text(encoding="utf-8")), args.now, read)
    args.out.mkdir(parents=True, exist_ok=True)
    for name, text in {
        "queue.html": render(result),
        "queue.json": json.dumps(result, indent=2, ensure_ascii=False) + "\n",
        "queue.md": as_text(result),
    }.items():
        (args.out / name).write_text(text, encoding="utf-8", newline="\n")

    cases = result["cases"]
    print(f"{sum(len(c['message_ids']) for c in cases)} emails -> {len(cases)} cases. Nothing was sent.")
    print(f"Labelled by {model.model_name()}: {result['labelled']}. The rest used the strict rules.\n" if read
          else "Strict rules only, no model.\n")
    if not result["export_is_fresh"]:
        print("WARNING: the ticket export is stale, so replies that depend on it were withheld.\n")
    for c in cases:
        print(f"{'!' if c['urgent'] else ' '} {LANES[c['lane']]:<32}{c['case']:<20}{', '.join(c['message_ids']):<16}{c['kind']}")
    print(f"\nOpen {(args.out / 'queue.html').resolve()}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
