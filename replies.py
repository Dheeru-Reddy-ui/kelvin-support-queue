"""Reply wording. Every date, time and ticket number comes from the export row passed in."""
import re

SIGN_OFF = "Kelvin Home Appliances Support"
MID_SENTENCE = {"Split AC": "split AC"}  # keep "AC" in capitals; the rest are lower-cased


def day(d):
    return f"{d:%A} {d.day} {d:%B}"


def _clock(hhmm):
    h, m = map(int, hhmm.split(":"))
    return f"{h % 12 or 12}{f':{m:02}' if m else ''} {'am' if h < 12 else 'pm'}"


def slot(row):
    """'14:00-17:00' -> '2 pm to 5 pm'. None if the slot is missing or malformed."""
    found = re.fullmatch(r"([01]\d|2[0-3]):([0-5]\d)-([01]\d|2[0-3]):([0-5]\d)", row.get("slot") or "")
    if not found:
        return None
    start, end = row["slot"].split("-")
    return f"{_clock(start)} to {_clock(end)}" if start < end else None


def _product(row):
    return MID_SENTENCE.get(row["product"], row["product"].lower())


def _letter(*paragraphs, hinglish=False):
    return "\n\n".join(["Namaste," if hinglish else "Hello,", *paragraphs, SIGN_OFF])


def scheduled(row, visit, hinglish):
    if hinglish:
        return _letter(f"Aapke {_product(row)} ki service ({row['ticket']}) {day(visit)} ko {slot(row).replace(' to ', ' se ')} ke beech booked hai.",
                       "Agar yeh time theek nahi hai, toh isi email par reply karke bata dijiye.", hinglish=True)
    return _letter(f"The technician visit for your {_product(row)} ({row['ticket']}) is booked for "
                   f"{day(visit)}, {slot(row)}.",
                   "If that time doesn't work for you, reply to this email and we'll help you change it.")


def awaiting_part(row, hinglish):
    if hinglish:
        return _letter(f"Aapke {_product(row)} ({row['ticket']}) ka ek part aana baaki hai, isliye visit ki date "
                       "abhi tay nahi hui hai. Part ki date abhi hamare paas nahi hai.",
                       "Intezaar ke liye hum maafi chahte hain.", hinglish=True)
    return _letter(f"The repair of your {_product(row)} ({row['ticket']}) is waiting for a part, so a visit "
                   "has not been booked yet. We don't have a date for the part at the moment.",
                   "We're sorry for the wait.")


def unassigned(row, hinglish):
    if hinglish:
        return _letter(f"Aapke {_product(row)} ki service request ({row['ticket']}) humein mil gayi hai, lekin abhi "
                       "technician assign nahi hua hai. Isliye hum abhi visit ki date nahi bata sakte.",
                       "Intezaar ke liye hum maafi chahte hain.", hinglish=True)
    return _letter(f"We have your service request for your {_product(row)} ({row['ticket']}), but a technician has "
                   "not been assigned yet, so we can't give you a visit date today.",
                   "We're sorry for the wait.")


def cancelled(row, visit):
    return _letter(f"As you asked, we have cancelled service request {row['ticket']} for your {_product(row)}. "
                   f"No technician will visit on {day(visit)}.")


def ask_for_ticket(given):
    return _letter(f"We could not find your request from the number {given}. Our ticket numbers have five digits "
                   "after SR, so one may be missing.",
                   "Please reply with the full number, or the phone number you used when you booked.")
