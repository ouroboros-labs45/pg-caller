"""The "Before you go" page: what each place said for sure (tea), what to check yourself (leaves), and what nobody said.

Only plain rules over what the calls stored. Every leaf names its rule and the line it came from; nothing is guessed.
The user's own target and limit are never in here: the page reads them from the search details when it draws.
"""
import re

from .agent import Brief

TESTS = [   # (words in the detail, the check on the visit): fixed, nothing written by a model
    (r"visit time|come and see|appointment", "Message before you leave to say you are coming."),
    (r"food|meal|tiffin|veg", "Ask to see the menu, and ask someone who lives there what is extra."),
    (r"deposit|advance|refund", "Ask someone who lives there how much of the deposit came back."),
    (r"electric|meter|power|current", "Ask to see the meter and last month's bill."),
    (r"water|geyser|shower", "Run the tap or shower once, in the morning if you can."),
    (r"gate|night|curfew|timing", "If it is normal for the area, come once after 9 pm. Optional."),
    (r"notice", "Ask someone who lives there, then get it in writing."),
    (r"wifi|internet|signal", "Check the signal and the wifi in the room."),
    (r"part|repair|spare", "Ask for the all-in price before the work starts."),
    (r"visit|inspection", "Ask at the door whether it is taken off the bill."),
    (r"warranty|guarantee", "Get it written on the bill, and keep the old part."),
    (r"price|rent|charge|extra|total", "Ask for the price in writing before you pay anything."),
]
QUESTION = re.compile(r"\?\s*$|^\s*(when|what|how|where|which|who|why)\b", re.I)
DEFAULT_TEST = "Ask again on the visit and get it in writing."


def test_for(label: str) -> str:
    return next((t for words, t in TESTS if re.search(words, label, re.I)), DEFAULT_TEST)


def _where(row: dict, key: str) -> dict | None:
    m = (row.get("moments") or {}).get(key)
    if not m or m.get("n") is None:
        return None
    return dict(round=m.get("round", row.get("round", 0)), place=row["place"]["id"], n=m["n"])


def _shape(text: str) -> str | None:
    """Only yes and no can be compared across places as the same kind of answer."""
    m = re.match(r"\s*(yes|no)\b", text or "", re.I)
    return m and m[1].lower()


def place(brief: Brief, row: dict, rows: list[dict]) -> dict:
    tea, leaves, nobody = [], [], []

    def leaf(rule: str, label: str, why: str, key: str | None = None, *more):
        if any(l["label"] == label for l in leaves):
            return
        at = [w for w in (_where(row, key) if key else None, *more) if w]
        leaves.append(dict(rule=rule, label=label, why=why, test=test_for(label), lines=at))

    # tea: every detail they answered, with the line it was said in
    for item in brief.must_include:                                      # what you said you need, and they said is in the price
        if item.id in (row.get("covers") or ()):
            tea.append(dict(label=item.label, text="Included", line=_where(row, f"item:{item.id}")))
    for label, text in (row.get("answers") or {}).items():
        if QUESTION.search(text or ""):
            continue                                                     # they asked back instead of answering: nobody said
        tea.append(dict(label=label, text=text, line=_where(row, f"answer:{label}")))
    for u in row.get("usual") or ():
        if u["state"]:
            tea.append(dict(label=u["label"], text=u["text"], line=_where(row, f"usual:{u['label']}")))
    if row.get("other_charges"):
        tea.append(dict(label="Other charges", text=row["other_charges"], line=_where(row, "charges")))

    # (a) they said it one way, then another
    for c in row.get("changed") or ():
        first = c.get("n_before") is not None and dict(round=c.get("r_before") if c.get("r_before") is not None else row.get("round", 0), place=row["place"]["id"], n=c["n_before"])
        later = c.get("n_after") is not None and dict(round=c.get("r_after") if c.get("r_after") is not None else row.get("round", 0), place=row["place"]["id"], n=c["n_after"])
        leaf("changed", c["what"], f"First said {c['before']}, later {c['after']}.", None, first, later)
    changed = {l["label"].lower() for l in leaves}
    tea = [t for t in tea if t["label"].lower() not in changed]          # a detail said two ways is not settled

    # (c) an extra charge with no amount
    if row.get("charges_clear") is False and row.get("other_charges"):
        leaf("extra_no_amount", "Extra charge", f"Said {row['other_charges']}, but no amount.", "charges")

    # (d) a price named but not promised
    if row.get("amount") and not row.get("firm"):
        key = next((k for k in (row.get("moments") or {}) if k.startswith("price:")), None)
        leaf("not_firm", "Price", f"Named {row.get('amount_text') or row['amount']}, but no clear yes when it was read back.", key)

    # (e) a yes or no unlike at least three other places that gave the same kind of answer
    for label, text in (row.get("answers") or {}).items():
        mine = _shape(text)
        others = [s for r in rows if r is not row and (s := _shape((r.get("answers") or {}).get(label, "")))]
        if mine and len(others) >= 3 and len(set(others)) == 1 and others[0] != mine:
            leaf("unlike_others", label, f"The others said {others[0]}.", f"answer:{label}")

    # nobody said: asked for, never answered. Never called a dodge
    answered = {t["label"].lower() for t in tea} | changed
    for q in brief.questions:
        if q.label.lower() not in answered:
            nobody.append(dict(label=q.label, test=test_for(q.label)))
    for u in row.get("usual") or ():
        if not u["state"] and u["label"].lower() not in answered:
            nobody.append(dict(label=u["label"], test=test_for(u["label"])))
    if row.get("amount") and row.get("other_charges") is None:
        nobody.append(dict(label="Other charges", test=test_for("charges")))
    return dict(id=row["place"]["id"], tea=tea, leaves=leaves[:5], nobody=nobody)


def skip_reason(row: dict, limit: int | None = None) -> str:
    """Why a place is not worth the trip, from facts only, never about the person. Never says the limit itself."""
    if row.get("available") is False:
        return f"Can't, offered {row['instead']}" if row.get("instead") else "Said they can't"
    if not row.get("suits", True):
        return "Said no to what you asked"
    if not row.get("amount"):
        return {"they hung up": "Hung up before a price", "the call broke": "Call broke off"}.get(row.get("outcome") or "", "Gave no price")
    if row.get("outcome") == "they hung up":
        return "Hung up before agreeing"
    if not row.get("firm"):
        return "Price not fixed"
    if not row.get("covers_all"):
        return "Not everything you asked for"
    if limit and (row.get("to_compare") or row["amount"]) > limit:
        return "Costs too much for you"
    return ""


def page(brief: Brief, rows: list[dict]) -> dict:
    """Which to see, which to skip and why, and each place's file. `rows` come from Search.results(), best first.
    Same group rule as Search.best(): real people first, and a practice price is never set against a real one."""
    people, practice = ([r for r in rows if r.get("kind") == k] for k in ("person", "practice"))
    group = people if any(r.get("available") for r in people) or not practice else practice
    see = [r["place"]["id"] for r in group if r.get("to_compare") and not skip_reason(r, brief.limit)][:2]
    skip = [dict(id=r["place"]["id"], why=skip_reason(r, brief.limit) or ("Costs more" if r in group else "Practice call, not compared")) for r in rows if r["place"]["id"] not in see]
    return dict(mode="go" if brief.per in ("month", "day") or brief.place_type in ("pg", "hostel", "room") else "book",
                see=see, skip=skip, practice=bool(group) and group[0].get("kind") == "practice",
                places=[place(brief, r, rows) for r in rows])
