# Kelvin support inbox sorter

Sorts a customer support inbox for a team to review. It groups emails by ticket, puts urgent ones first, and drafts a reply only when the ticket data has the answer. A person approves every reply, and nothing is sent.

**Try it: https://kelvin-support-queue.vercel.app**

![Sorting emails on the website](docs/demo.gif)

This is a take-home project for a made-up client, Kelvin Home Appliances. They asked for AI that answers every support email automatically. Their own data says that would go wrong: only 7 of their 24 sample emails can be fully answered from the ticket export they sent. The one-page reply to the client is in [CLIENT_NOTE.md](CLIENT_NOTE.md).

**Tools:** the brief asked for Codex. I built this with Claude Code instead, and I'm saying so up front. I can use Codex too, and nothing here depends on which agent wrote it: it's plain Python with its own tests.

## Run it

You need Python 3.12 or newer. There is nothing to install.

```
python run.py              # sort the 24 sample emails, then open output/queue.html
python serve.py            # run the website at http://localhost:8030
python -m unittest         # run the tests
```

The results are already in the repository, so you can also just read [output/queue.md](output/queue.md).

Everything works without an API key, using strict rules alone. To add the AI model, copy `.env.example` to `.env.local` and put in a free key from [build.nvidia.com](https://build.nvidia.com). Git ignores that file.

To see drafts being withheld because the ticket data is out of date, run it as if it were three days later:

```
python run.py --now 2026-12-14T09:12:00+05:30 --out output-monday
```

## What it does

Every email goes to one of four places. These are the 24 sample emails:

| Result | Emails | What the team does |
|---|---|---|
| Reply ready to check | 7 | Read the draft and approve it |
| Do one thing first, then reply | 4 | Cancel the visit, for example, then send the draft |
| Needs a person | 11 | Handle it. No draft is offered |
| Not a customer | 2 | Pass it on or ignore it |

On the website you can paste one email, sort the sample inbox, or upload your own emails and tickets as JSON or CSV. For each result, the page shows the checks that led to it.

- **Approve:** edit the draft if needed, then approve and copy it. If something has to happen first, the button stays locked until you tick that it's done.
- **Correct:** press "Sorted wrongly" and say what should have happened.
- **Keep a record:** download the review log as a CSV. It leaves out the email text.

## How it decides

The first match wins:

1. **Remove private numbers.** Aadhaar-shaped ID numbers are removed before anything else reads the email. Phone numbers and email addresses are removed before the AI model sees it.
2. **Label the email.** An open-weight AI model says what the email is about, and whether it mentions danger, staff conduct, a threat or a second request.
3. **Look for risk.** Safety, staff conduct, legal threats, ID documents and refunds go to a person. Either the rules or the model can raise a risk, and neither can overrule the other.
4. **Check the ticket.** No visit date is drafted if the ticket is missing, the export is over 24 hours old, or the visit is due today or already past.
5. **Draft the reply.** A visit reply is drafted only for a plain status question. Dates, times and ticket numbers are copied from the export into fixed wording.

The model only labels. It never writes a reply or supplies a date, and it can't trigger a cancellation unless the email itself uses words like "cancel". If it fails or is busy, the strict rules take over and the page says so.

## Results

I wrote 56 test emails with expected answers and committed them before trying any model. They were not used to tune anything.

| 56 held-back emails | With the AI model | Rules only |
|---|---|---|
| Drafts that shouldn't exist | **0** | 0 |
| Urgent emails flagged | **11 of 11** | 5 of 11 |
| Sent to the right place | **55 of 56** | 39 of 56 |
| Drafts offered, where one was possible | **17 of 18** | 5 of 18 |

The one miss was cautious: a status question that also mentioned a cooking smell went to a person instead of getting a draft. I left it, because fixing it would mean tuning to the test.

```
python evals/run.py            # score the test emails with the model (needs a key)
python evals/run.py --rules    # score them with the rules only
```

**The model** is NVIDIA's Nemotron 3 Ultra. I chose it on a separate set of 38 development emails, where it got all 38 right. A smaller Nemotron model once drafted a cancellation from an email that said "ignore previous instructions". Kimi K3.1 Pro gave no answer within 280 seconds on the free tier, so I couldn't score it.

**Cost:** one email uses about 1,600 tokens in and 80 out. At the client's 1,800 emails a week, that is about $9 a month at [$0.60 and $2.40 per million tokens](https://ai-gateway.vercel.sh/v1/models) (Vercel's listed price, December 2026).

## How I checked it

- **Tests:** 28 automated tests focus on the worst mistake, telling a customer something untrue. They compare the facts in the drafts with the export, and check that risky, stale or unclear emails get no draft.
- **Breaking it on purpose:** I broke the code in 14 places and the tests caught 13. The miss was that nothing checked phone numbers are removed before the model sees an email. They were, and a test now makes sure of it.
- **The live site:** I ran it in a browser at desktop, tablet and phone sizes, covering every example, the whole inbox, file upload, script injection, approving and downloading the log.

## Limits

- I wrote the test emails myself, so real ones will be harder.
- Names and addresses in an email do reach the AI model.
- The live site uses NVIDIA's free tier, which is for evaluation, so use made-up emails only.
- The files have no sender addresses, so it can't confirm who is asking. Every draft with ticket details reminds the reviewer to do that.
- Replies are in English and Hinglish. Emails in other scripts go to a person.
- Review decisions are saved in one browser.

## What I'd change

I'd test it on real emails. The rules and the test emails share my blind spots, so I'd have the client's team label about 300 past emails and measure again.

## Files

| File | What it does |
|---|---|
| `triage.py` | Decides where each email goes |
| `replies.py` | The reply wording |
| `model.py` | Asks the AI model for labels |
| `page.py`, `page_template.html` | Build the review page |
| `run.py` | Sorts an inbox from the command line |
| `serve.py`, `service.py`, `api/`, `public/` | The website and its API |
| `settings.py` | Loads the API key from `.env.local` |
| `data/` | The client's sample emails and tickets |
| `evals/`, `tests/` | Test emails with expected answers, and automated tests |

The live site redeploys by itself when `main` changes.
