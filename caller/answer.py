"""The one honest answer: which place came out best, in sentences made only from what was heard."""
import re

from . import changed, group
from .agent import RIVALS, Brief, Call
from .lines import covers_text, price_text
from .money import rupees
from .own import as_quote


def money(brief: Brief, amount: int | None) -> str | None:
    return group.price_for_one("en-IN", brief, price_text("en-IN", amount, brief.per)) if amount is not None else None


def for_all(brief: Brief, amount: int | None) -> str | None:
    """"₹24,000 a month for all 3", when a price was asked for several."""
    return f"{price_text('en-IN', amount * brief.count, 'job' if brief.per == 'piece' else brief.per).removesuffix(' in total')} for all {brief.count}" if brief.count and amount is not None else None


def covered(brief: Brief, covers) -> str:
    say = [(i.id in covers, i.say["en-IN"]) for i in brief.must_include]
    return covers_text("en-IN", [s for inside, s in say if inside], [s for inside, s in say if not inside])


def shown_answers(brief: Brief, answers: dict) -> dict:
    """'5000' for a deposit is shown as '₹5,000'."""
    amounts = {q.label for q in brief.questions if q.kind == "amount"}
    shown = {}
    for label, text in answers.items():
        text = re.sub(rf"^{re.escape(label)}(?: is|:) (?=\S)", "", text, flags=re.I)       # "electricity is separate"
        shown[label] = f"₹{rupees(int(text))}" if label in amounts and text.isdigit() and int(text) >= 100 else text
    return shown


def shown_charges(text: str | None) -> str | None:
    """'maintenance 300' is shown as 'maintenance ₹300'."""
    return text and re.sub(r"(?<![₹\d.,])(\d{2,6})(?![\d,.]*\d|\s*(?:%|per ?cent|days?|km|hours?|floors?))", lambda m: f"₹{rupees(int(m[1]))}", re.sub(r"(?i)\b(?:rs\.?|rupees)\s*(?=\d)", "", text))


def last_reply(history: list[dict], terms: list | None = None) -> dict | None:
    """The final price as we read it back, and what they said to that. `terms`: only a read-back of exactly this amount and these other charges."""
    for i in range(len(history) - 2, -1, -1):
        if history[i].get("move") == "confirm" and (not terms or history[i].get("terms") in (None, terms)):
            after = next((h for h in history[i + 1:] if h["who"] == "them" or h.get("move") != "again"), None)      # "could you repeat?" may come between
            if not after or after["who"] != "them":
                continue
            asked, reply = history[i], after
            said = asked.get("en") or asked["text"]
            return dict(asked=said[max(0, said.find("So that's")):],      # without an answer we gave first
                         said=reply["text"], en=reply.get("en"), clip=reply.get("clip"))
    return None


NOT_MENTIONED = "Not mentioned, confirm before paying"
USUAL = {"included": "Included", "extra": "Extra", "none": "Not offered", None: NOT_MENTIONED}


def row(call: Call) -> dict:
    s, b = call.summary(), call.brief
    asked = [q for q in s["unanswered"] if q]
    f, amount = s["facts"], s["amount"]
    clear = s["clear"] and f["available"] is True and b.ask_price
    suits = b.ask_price or not (main := _main_question(b)) or f["answers"].get(main.label, "").lower().startswith("yes")
    return dict(suits=suits, place=s["place"], outcome=s["outcome"], available=f["available"], instead=f["instead"], amount=amount if clear else None,
                amount_text=money(b, amount) if clear else None, first_amount=s["first_amount"], first_text=money(b, s["first_amount"]),
                came_down=bool(clear and s["first_amount"] and amount + s["extra"] < s["first_amount"]), total_text=money(b, amount + s["extra"]) if clear else None, count=b.count, for_all_text=for_all(b, amount + s["extra"]) if clear else None, covers=s["covers"], covers_text=covered(b, s["covers"]) if clear else "",
                covers_all=s["covers_all"], clear=clear, firm=s["firm"], other_charges=shown_charges(f["other_charges"]), answers=shown_answers(b, f["answers"]),
                extra_text=s["extra_text"] if clear else "", charges_clear=s["charges_clear"],
                to_compare=(amount + s["extra"]) if clear else None, trust=s["trust"], quote=s["quote"] if clear else None, reply=last_reply(s["history"], [amount, f["other_charges"]]) if clear else None, news=s["news"], asked_you=asked,
                usual=[dict(label=k, state=v, text=USUAL[v]) for k, v in f["usual"].items()], changed=changes(call), moments=f.get("moments") or {}, went_up_from=money(b, f["raised_from"]) if clear and f["raised_from"] else None)


def changes(call: Call) -> list[dict]:
    """What they said one way first and another way later: both, with the number of the line each was said in.
    `r_before`, `r_after`: the round of calls, filled in when the round is kept."""
    f, b, now = call.facts, call.brief, changed.told(call.facts, call.brief)
    out = []
    for c in f.changed:
        text = dict(what="Price", before=money(b, c["was"][0]), after=money(b, c["now"])) if c["key"] == "price" else changed.shown(c["key"], b, tuple(tuple(x) if isinstance(x, list) else x for x in c["was"]), now[c["key"]])
        out.append(text | {k: c[k] for k in ("n_before", "n_after", "r_before", "r_after")})
    return out


def not_mentioned(brief: Brief, r: dict) -> list[str]:
    """Everything the user may still have to pay for that the place said nothing about."""
    out = [u["label"].lower() for u in r.get("usual", []) if not u["state"]] + [q.label.lower() for q in brief.questions if q.kind == "amount" and q.label not in r["answers"]]
    return out + ["other charges"] * (r["other_charges"] is None)


def rank(r: dict) -> tuple:
    """Best first: a clear price for everything asked, that they said yes to, then the lowest once named extras are added.
    At the same price, a place with nothing else to pay comes first."""
    return (r["available"] is not True, not r.get("suits", True), not r["clear"], not r["covers_all"], not r["firm"], not r.get("charges_clear", True), r["to_compare"] or 0, (r["other_charges"] or "").lower() != "none")


def _main_question(brief: Brief):
    """When price does not matter, the first yes or no question is what the user wants to know."""
    return next((q for q in brief.questions if q.kind == "yes_no"), None)


def _names(rows: list[dict]) -> str:
    names = [r["place"]["name"] for r in rows]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def answer(brief: Brief, rows: list[dict]) -> dict:
    """title and detail for the top of the page. rows must be ranked."""
    can, total = [r for r in rows if r["available"]], len(rows)
    clear = [r for r in can if r["clear"]]
    if not can:
        later = [f"{r['place']['name']} offered {r['instead']}." for r in rows if r["instead"]]
        heard = [r for r in rows if r["available"] is False]
        title = "None of them can do it." if len(heard) == total else "No one said yes this time."
        return dict(title=title, detail=" ".join(later), place=None)
    if not brief.ask_price:
        if not brief.questions:
            return dict(title=f"{_names(can)} said yes.", detail=f"{len(can)} of {total} said they can.", place=can[0]["place"]["id"])
        main = _main_question(brief) or brief.questions[0]
        good = [r for r in can if r.get("suits", True) and r["answers"].get(main.label)]
        said = [f"{r['place']['name']}: {r['answers'].get(main.label, 'did not say').rstrip('.')}." for r in can]
        title = "No one said yes." if not good else f"{_names(good)} said yes." if main.kind == "yes_no" else f"{_names(good)} answered."
        return dict(title=title, detail=" ".join([main.ask["en-IN"], *said]), place=good[0]["place"]["id"] if good else None)
    if not clear:
        return dict(title="No one gave a clear price this time.", detail=f"{_names(can)} can do it, but there is no price from the call.", place=None)
    best = clear[0]
    name, detail = best["place"]["name"], []
    more = f"{best['extra_text']} extra" if best.get("extra_text") else ""
    if not best.get("charges_clear", True):
        more += (" and an" if more else "an") + " extra charge, amount unclear"
    price = f"{best['amount_text']}{', ' + best['covers_text'] if best['covers_text'] else ''}{f', plus {more}' if more else ''}"
    named = best["amount_text"] + (f" plus {more}" if more else "")
    if best["firm"]:
        title = f"{name}: {named}"
        detail.append(f"They said yes to {price}, when it was read back.")
    else:
        title = f"No one promised a price. The lowest named was {named}, at {name}"
        detail.append(f"That is {price}.")
    if best.get("for_all_text"):
        detail.append(f"That is {best['for_all_text']}{', with the extra' if best.get('extra_text') else ''}.")
    if best["came_down"]:
        detail.append(f"They first asked {best['first_text']}{', with the extra' if best.get('extra_text') else ''}.")
    if best.get("went_up_from"):
        detail.append(f"It went up during the call: they had said {best['went_up_from']} in all.")
    for c in best.get("changed") or ():
        if c["what"] != "Price":
            detail.append(f"{c['what']} changed: first {c['before']}, later {c['after']}.")
    if best["other_charges"] and best["other_charges"].lower() != "none":
        detail.append(f"Extra: {best['other_charges']}.")
    if missing := not_mentioned(brief, best):
        detail.append(f"{NOT_MENTIONED}: {', '.join(missing)}.")
    if (own := as_quote(brief)) and set(own.covers) == set(best["covers"]) and best.get("charges_clear", True):
        less = own.amount - best["to_compare"]
        detail.append("That is the same as the quote you already have." if not less else f"That is ₹{rupees(less)} less than the quote you already have." if less > 0 else f"The quote you already have, {money(brief, own.amount)}, is lower.")
    for r in clear[1:]:
        if best["firm"] and r["firm"] and r["amount"] == best["amount"] and r["covers"] == best["covers"] and (r["other_charges"] or "").lower() not in ("", "none"):
            detail.append(f"{r['place']['name']} agreed to the same price, but with this extra: {r['other_charges']}.")
    if not best["covers_all"]:
        detail.append("No one covered everything you asked for.")
    if brief.budget and best["to_compare"] > (brief.limit or brief.budget):
        # the limit itself is private, and this text can be copied and sent
        detail.append("That is over your upper limit." if brief.limit else f"That is over your budget of {money(brief, brief.budget)}.")
    return dict(title=title + ("" if title.endswith(".") else "."), detail=" ".join(detail), place=best["place"]["id"])


def best_moment(brief: Brief, calls: list[Call]) -> dict | None:
    """A price drop right after we named another place's real price, with both recordings.

    One that ended in a yes is shown before one that did not; then the biggest."""
    found = []
    for call in calls:
        for i, h in enumerate(call.history):
            if h.get("move") not in RIVALS or i + 1 >= len(call.history):
                continue
            rival, reply, quotes = h["rival"], call.history[i + 1], [q for q in call.board.quotes if q.place_id == call.place.id]
            before = h["ours"]
            source, english = next(((c, x.get("en")) for c in calls for x in c.history if x.get("clip") and x["clip"] == rival["clip"]), (None, None))
            after = next((q for q in quotes if q.turn == h["turn"] + 1), None)
            if after and after.amount < before and call.facts.available:
                found.append(((call.outcome == "price agreed", before - after.amount), dict(
                    rival=dict(name=rival["name"], amount_text=money(brief, rival["amount"]), said=rival["said"], en=english, clip=rival["clip"], other_charges=source and shown_charges(source.facts.other_charges)),
                    place=dict(name=call.place.name, before_text=money(brief, before), after_text=money(brief, after.amount), said=reply["text"], en=reply.get("en"), clip=reply.get("clip"), other_charges=shown_charges(call.facts.other_charges)),
                    line=h["text"], line_en=h.get("en"), line_clip=h.get("clip"))))
    return max(found, key=lambda x: x[0])[1] if found else None
