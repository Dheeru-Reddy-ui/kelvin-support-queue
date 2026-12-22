# Kelvin support inbox: a review queue, not an auto-reply bot

The client asked for AI that answers every support email automatically. Their own data says that would go wrong: of the 24 sample emails, only 7 can be fully answered from the ticket export they sent.

**Try it: https://kelvin-support-queue.vercel.app**

So this turns the inbox into a queue the team can work through. It groups emails by ticket, puts urgent cases first, and drafts a reply only when the export has the answer. A person approves every reply. Nothing is sent.

**Tools:** the brief asked for Codex. I used a different AI coding agent instead, and I'm saying so up front. The test emails, their expected answers and every number below are in this repository, so you can check them.

![The review queue in use](docs/demo.gif)

## Run it

Python 3.12 or newer (tested on 3.12 and 3.13). Nothing to install. It works without an API key.

```
python run.py
```

Then open `output/queue.html`. The results for all 24 emails are already in the repository, so you can also just read [output/queue.md](output/queue.md).

```
python -m unittest
```

To see what happens when the export is out of date, run it as if it were the Monday the client wrote. The replies that depend on ticket data are withheld:

```
python run.py --now 2026-12-14T09:12:00+05:30 --out output-monday
```

To run the website on your own computer:

```
python serve.py
```

To use the AI model as well, copy `.env.example` to `.env.local` and add a key. That file is git-ignored.

The note to the client is in [CLIENT_NOTE.md](CLIENT_NOTE.md).

## What it does with the 24 emails

| Result | Cases | Emails |
|---|---|---|
| Reply ready to check | 6 | 7 |
| Do one thing first, then reply | 4 | 4 |
| Needs a person | 9 | 11 |
| Not a customer | 2 | 2 |

## What the data says that the brief doesn't

- The brief says "last Thursday's inbox". The emails are from Friday 11 December.
- 24 emails is under a tenth of a day at 1,800 a week, so these percentages are a hint, not a forecast.
- The export was taken at 07:00, before the first email. It can't say where a technician is at noon.
- SR-39877 is closed in the export, but the customer says the machine is leaking again.
- SR-40160 isn't in the export. SR-4011 is a digit short and could be several tickets, so the code never guesses.
- There are no sender addresses, so ownership of a ticket can't be checked. Each draft tells the reviewer to check it.
- One email contains an Aadhaar number. It is removed before anything else reads the text.

## How it decides

`triage.py` works in this order, and the first match wins:

1. Remove Aadhaar-shaped numbers.
2. Ask an open-weight model to label each email: what it's about, and whether it mentions danger, staff conduct, a threat or a second request. Phone numbers and email addresses are removed first.
3. Group emails that quote the same ticket.
4. Send anything risky to a person: safety, staff conduct, legal threats, ID documents, refunds. Either the rules or the model can raise this, and neither can overrule the other.
5. Withhold the draft if the export is over 24 hours old, the ticket is missing, or the visit is due today or already past.
6. Draft a visit reply only if the model finds a status question and nothing else. If the model is unavailable, **every word** must belong to a plain status question.

`replies.py` holds the wording, and every date, time and ticket number in it comes from the export. `page.py` builds the review page.

**What the model can't do.** It never writes a reply or supplies a date. It can only pass an email to a person, or confirm that an unusually worded question is a simple one. If it fails or is busy, the strict rules take over and the page says so.

`service.py` is the website's API and `model.py` is the model call.

## How I checked it

- The tests cover the mistake I'd least want to make: telling a customer something untrue. They compare every fact in every draft with the export, and check that risky, stale or unclear cases get no draft.
- I tried 18 made-up emails that weren't in the sample. An early version drafted a visit date for 6 it should have passed to a person, including "technician took money and left". It was looking for bad phrases. I reversed it to allow only known-safe words. Most of those emails are now tests.
- I broke the code on purpose in nine places. The tests caught all nine.
- I clicked through the page in a browser: approving, editing, undoing, reloading and downloading the log.

Getting all 24 right proves little, because the rules were written with those emails in view. Real accuracy needs emails the rules haven't seen.

## What I'd change

**The word list.** It is safe but strict, so an ordinary question phrased in a new way goes to a person. I'd replace it with a model that only labels what the email is asking, and keep the other checks and the templates as they are. I'd first measure it against about 300 past emails labelled by the client's team.

Other limits:

- The urgent list can miss a hazard described in unusual words. That email still reaches a person, but without the urgent flag.
- Hinglish works for simple questions. The wording should be checked by a fluent speaker on their team. Other scripts go to a person.
- Review decisions are saved in one browser. Three people sharing a queue would need a small shared database.

## At 1,800 emails a week

It would need a mailbox connection, live ticket lookups instead of a daily file, a shared queue with logins, and a limit on how long emails are kept.

| Per month (7,800 emails) | Estimate |
|---|---|
| Model that labels each email | about $20 |
| Hosting and database | $50 to $100, my guess |
| Team's review time at 1 minute an email | 130 hours |

The model figure assumes 1,500 tokens in and 300 out per email on GPT-5.4 mini, at [$0.75 and $4.50 per million tokens](https://developers.openai.com/api/docs/models/gpt-5.4-mini) (checked December 2026). The real cost is people's time, so what matters is fewer emails and faster reviews, not a cheaper model.

## How the team would review, correct and trust it

- **Review:** the email, the ticket facts and the draft sit side by side. Drafts that need a step first stay locked until someone ticks that it's done.
- **Correct:** edit the draft, or press "Sorted wrongly" and say what should have happened. The review log downloads as a CSV without any email text.
- **Trust:** count factual corrections for each type of email. If 300 replies in a row need none, the true error rate is probably under 1% (95% confidence). Only then consider sending that one type automatically, and keep spot-checking it.
