"""One search from request to result, kept in a file on this computer so it can be opened again."""
import asyncio
import json
import re
import secrets
import shutil
import time
from dataclasses import asdict, replace
from pathlib import Path

from . import before as visit, hunt as hunts
from .agent import Brief, Cover, Facts, Item, Place, Question
from .answer import answer, money, rank
from .board import Quote
from .charges import Charge
from .brief import NeedMore, plan
from .lines import LANGUAGES
from .nudge import MOST, understood
from .money import reveals
from .own import note
from .person import LONGEST, PICK_UP, PersonLine
from .practice import OWNERS, PracticePlace
from .sarvam import STATE

FOLDER = (STATE or Path(__file__).parent.parent / "data") / "searches"
ID = re.compile(r"[\w-]{6,24}")
NOTES = {o[0]: o[5] for o in OWNERS}
links: dict[str, PersonLine] = {}        # the secret part of a call link: the call it opens


def load_brief(d: dict) -> Brief:
    return Brief(**d | dict(must_include=[Item(**i) for i in d["must_include"]], questions=[Question(**q) for q in d["questions"]]))


def load_facts(d: dict) -> Facts:
    return Facts(**d | dict(covers={k: Cover(**c) for k, c in d["covers"].items()}, charges=None if d.get("charges") is None else [Charge(**c) for c in d["charges"]]))


class Search:
    def __init__(self, request: str, details: dict):
        self.id, self.created, self.request = secrets.token_urlsafe(9), time.time(), request
        self.details = details
        self.brief: Brief | None = None
        self.left_out: list[dict] = []
        self.practice: list[PracticePlace] = []
        self.saved: list[dict] = []          # real places, for the user to ring themselves. Never part of a round
        self.rounds: list[dict] = []
        self.minds: dict[str, list] = {}     # what each practice owner remembers
        self.hunt: hunts.Hunt | None = None
        self.watchers: set = set()
        self.deleted = False

    # ---- on disk ----

    @property
    def folder(self) -> Path:
        return FOLDER / self.id

    def save(self) -> None:
        if self.deleted:
            return
        self.folder.mkdir(parents=True, exist_ok=True)
        new = self.folder / "search.new"
        keep = dict(id=self.id, created=self.created, request=self.request, details=self.details, brief=self.brief and asdict(self.brief),
                    left_out=self.left_out, practice=[asdict(p) for p in self.practice], saved=self.saved, rounds=self.rounds, minds=self.minds)
        new.write_text(json.dumps(keep, ensure_ascii=False))
        new.replace(self.folder / "search.json")

    @classmethod
    def load(cls, folder: Path) -> "Search":
        d = json.loads((folder / "search.json").read_text())
        self = cls(d["request"], d["details"])
        self.id, self.created, self.left_out, self.saved, self.rounds, self.minds = (d[k] for k in ("id", "created", "left_out", "saved", "rounds", "minds"))
        self.brief = d["brief"] and load_brief(d["brief"])
        self.practice = [PracticePlace(**p | dict(place=Place(**p["place"]))) for p in d["practice"]]
        for r in self.rounds:
            if not r["done"]:                # the app was closed in the middle
                r["done"] = True
                for call in r["calls"].values():
                    if call["state"] != "ended":
                        call |= dict(state="ended", outcome="the app was closed during this call", partial="")
                    for n in call.get("nudges", ()):
                        n |= dict(state="left_out", why="The call ended first.") if n["state"] == "waiting" else {}
        return self

    async def delete(self) -> None:
        self.deleted = True                  # from here on nothing is written any more
        self.stop()
        if self.busy:
            await asyncio.wait({self.hunt.task}, timeout=10)
        shutil.rmtree(self.folder, ignore_errors=True)
        for r in self.rounds:
            shutil.rmtree(hunts.RUNS / r["id"], ignore_errors=True)

    # ---- calls ----

    @property
    def busy(self) -> bool:
        return bool(self.hunt and self.hunt.task and not self.hunt.task.done())

    def check_names(self, names: list[str]) -> None:
        if any(reveals(n, self.brief.limit) for n in names):
            raise NeedMore("A name has your private upper limit in it, and the person would see it.")

    def _hunt(self, client, brief: Brief, target: int | None) -> hunts.Hunt:
        hunt = self.hunt = hunts.Hunt(client, replace(brief, own_quote=self.details.get("own_quote")))
        self.rounds.append(dict(id=hunt.id, target=target, at=time.time(), done=False, calls={}, results=[], facts={}, quotes={}))
        hunt.watcher = self._event
        return hunt

    def _person(self, hunt, place: Place) -> None:
        hunt.add_person(place)
        token = secrets.token_urlsafe(24)
        links[token] = hunt.lines[place.id][1]
        self._card(place, "person", link=token)

    def _card(self, place: Place, kind: str, **more) -> None:
        self.rounds[-1]["calls"][place.id] = dict(id=place.id, name=place.name, lang=place.lang, language=LANGUAGES[place.lang], kind=kind, state="ringing", outcome=None, lines=[], partial="", facts={}, **more)

    def start(self, client, practice: list[str], people: list[dict], spoken: bool = False) -> None:
        """`spoken`: the practice owners talk instead of write, which costs about seven times as much."""
        self.check_names([p["name"] for p in people])
        hunt = self._hunt(client, self.brief, None)
        for who in self.practice:
            if who.place.id in practice:
                (hunt.add_practice if spoken else hunt.add_text)(who)
                self._card(who.place, "practice")
        for n, p in enumerate(people, 1):
            self._person(hunt, Place(f"link{n}", p["name"], p["lang"]))

    def again(self, client, target: int, places: list[str]) -> None:
        """Ring some of them back and ask for `target`."""
        known = {r["place"]["id"]: self.rounds[r["round"]] for r in self.results()}          # the round each one's offer is from
        chosen = [k for k in known if k in places and self.can_ring_back(k)]
        if not chosen:
            raise NeedMore("None of these places can be rung back.")
        b = self.brief
        cheapest = min(r["to_compare"] for r in self.results() if r["place"]["id"] in chosen)
        if not 0 < target < cheapest:
            raise NeedMore(f"Your new target has to be below {money(b, cheapest)}.")
        if b.limit and target >= b.limit:            # the target is said on the call, the limit never is
            raise NeedMore("Your new target has to be below your upper limit, which stays private.")
        hunt = self._hunt(client, replace(b, budget=target, bargain=True), target)
        practice = {p.place.id: p for p in self.practice}
        for key in chosen:
            old = known[key]
            if key in practice:
                hunt.add_text(practice[key], self.minds.get(key))
                self._card(practice[key].place, "practice")
            else:
                card = old["calls"][key]
                self._person(hunt, Place(key, card["name"], card["lang"]))
            quote = old["quotes"].get(key)
            hunt.spoke_before(key, load_facts(old["facts"][key]), quote and Quote(**quote | dict(covers=tuple(quote["covers"]))))

    def can_ring_back(self, key: str) -> bool:
        return any(r["place"]["id"] == key and r["to_compare"] and r["available"] for r in self.results())

    async def run(self) -> None:
        hunt, now = self.hunt, self.rounds[-1]
        try:
            await hunt.run()
        finally:
            for call in now["calls"].values():
                if call["state"] != "ended":
                    call |= dict(state="ended", outcome=call["outcome"] or "the call broke", partial="")
            for token in [t for t, line in links.items() if line.hunt is hunt]:
                del links[token]
            for call in now["calls"].values():
                call["link"] = None
            now["done"] = True
            self.save()
            self.tell(type="round")

    def stop(self, place_id: str | None = None) -> None:
        if self.busy:
            self.hunt.stop(place_id)

    def listened(self, number: int, place_id: str, n: int, seconds: float) -> None:
        """Someone is playing this line of a written call now. If the call is still going, it keeps to their pace."""
        if self.busy and number == len(self.rounds) - 1:
            self.hunt.listened(place_id, n, seconds)

    async def nudge(self, place_id: str | None, text: str) -> None:
        """The user adds something while calls are going on, for one place or for all of them. Each caller says it at its next turn."""
        hunt, cards = self.hunt, self.rounds[-1]["calls"] if self.rounds else {}
        if not self.busy or not (going := hunt.going(place_id)):
            raise NeedMore("That call is over.")
        if all(len(cards[k].get("nudges", ())) >= MOST for k in going):
            raise NeedMore(f"{MOST} messages is enough for one call.")
        note = await understood(hunt.client, self.brief, text, [cards[k]["lang"] for k in going], self.brief.limit)
        going = [k for k in hunt.going(place_id) if k in hunt.calls and cards[k]["state"] != "ended" and len(cards[k].get("nudges", ())) < MOST]          # some may have ended meanwhile
        if hunt is not self.hunt or not going:
            raise NeedMore("That call ended before it could be said.")
        for k in going:
            nudge = dict(id=secrets.token_urlsafe(4), text=text, label=note["label"], kind=note["kind"], state="waiting", why=None)
            cards[k].setdefault("nudges", []).append(nudge)
            hunt.calls[k].nudges.append((note, nudge))
            self.tell(type="call", call=cards[k])

    def _nudged(self, key: str, card: dict, over: bool = False) -> None:
        """How each thing the user added stands: the caller marks it when it is said, the answer or the end of the call does the rest."""
        answers = self.hunt.calls[key].facts.answers if key in self.hunt.calls else {}
        for n in card.get("nudges", ()):
            if n["state"] == "asked" and n["label"] in answers:
                n |= dict(state="answered", answer=answers[n["label"]])
            elif over and n["state"] == "waiting":
                n |= dict(state="left_out", why="The call ended first.")

    def _event(self, e: dict) -> None:
        now, key = self.rounds[-1], e["place"]
        if not key:
            return
        card = now["calls"][key]
        if e["type"] == "partial":
            card["partial"] = e["text"]
        elif e["type"] == "line":
            card["partial"] = ""
            card["lines"].append(dict(n=e["n"], who=e["who"], lang=e.get("lang", card["lang"]), text=e["text"], en=e.get("en"), clip=e.get("clip"), rival=e.get("rival"), move=e.get("move"), offer=e.get("offer")))
        elif e["type"] == "gloss":
            for x in card["lines"]:
                if x["n"] == e["n"]:
                    x["en"] = e["en"]
        elif e["type"] == "language":
            card |= dict(lang=e["lang"], language=LANGUAGES[e["lang"]])
            for x in card["lines"]:             # they had already changed in the line that made us change
                x["lang"] = e["lang"] if x["n"] == e.get("n") else x["lang"]
        elif e["type"] == "facts":
            before, now_at = card["facts"].get("to_compare"), e.get("to_compare")
            card["facts"] = {k: v for k, v in e.items() if k not in ("type", "place", "n")}
            if now_at and now_at != before and (line := next((x for x in card["lines"] if x["n"] == e["n"]), None)):
                line["price"] = now_at           # for the page: where their price stood after these words
        elif e["type"] == "state":
            card |= dict(state=e["state"], outcome=e.get("outcome"), partial="")
            if e["state"] == "live":
                card |= dict(since=time.time(), style=e.get("style"))
            if e["state"] == "ended":
                self._note(key)
        self._nudged(key, card, over=card["state"] == "ended")
        self.tell(type="call", call=card)

    def _note(self, key: str) -> None:
        """Keep what one finished call gave."""
        now, hunt = self.rounds[-1], self.hunt
        call, line = hunt.calls[key], hunt.lines[key][1]
        number = len(self.rounds) - 1
        for m in call.facts.moments.values():
            m.setdefault("round", number)
        for c in call.facts.changed:
            c |= {k: number if c[k] is None else c[k] for k in ("r_before", "r_after")}
        now["facts"][key] = asdict(call.facts)
        latest = hunt.board_for(key).latest(key)
        now["quotes"][key] = asdict(latest) if latest else None
        now["results"] = json.loads(json.dumps(hunt.ending()["results"]))
        now["calls"][key]["seconds"] = round(time.time() - now["calls"][key].get("since", time.time()))
        if line.kind == "practice":
            self.minds[key] = line.mind.messages
        self.save()

    def tell(self, **message) -> None:
        for queue in self.watchers:
            queue.put_nowait(message)

    # ---- what the page shows ----

    def results(self) -> list[dict]:
        """The latest word from every place, best first."""
        latest = {}
        for n, r in enumerate(self.rounds):
            for row in r["results"]:
                if r["calls"][row["place"]["id"]]["state"] == "ended":
                    old = latest.get(row["place"]["id"])
                    if old and old["available"] and not row.get("news", True):
                        continue             # they hung up or said nothing new: what they told us before still stands
                    if old and old["to_compare"] and not row["to_compare"] and row["available"] is not False:
                        continue             # a second call that led nowhere does not wipe the first
                    first = old or row
                    latest[row["place"]["id"]] = row | dict(round=n, first_amount=first["first_amount"], first_text=first["first_text"],
                                                            came_down=bool(row["to_compare"] and first["first_amount"] and row["to_compare"] < first["first_amount"]))
        return sorted(latest.values(), key=rank)

    def best(self) -> dict | None:
        """The answer comes from real people when any took a call. A practice price is never set against a real one."""
        rows = self.results()
        if not rows:
            return None
        people, practice = ([r for r in rows if r["kind"] == k] for k in ("person", "practice"))
        group = people if any(r["available"] for r in people) or not practice else practice
        return answer(replace(self.brief, own_quote=self.details.get("own_quote")), group) | dict(kind=group[0]["kind"], mixed=len({r["kind"] for r in rows}) > 1)

    def title(self) -> str:
        d = self.details
        return d["want"] + (f" in {d['area']}" if d["area"] and d["area"].lower() not in d["want"].lower() else "")

    def step(self) -> str:
        return "details" if not self.brief else "who" if not self.rounds else "calls" if self.busy else "result"

    def view(self) -> dict:
        shown, own = self.brief and plan(self.brief, self.left_out), self.brief and self.details.get("own_quote")
        return dict(id=self.id, created=self.created, request=self.request, title=self.title(), step=self.step(), busy=self.busy, details=self.details, plan=shown, own_quote_note=own and note(replace(self.brief, own_quote=own)),
                    practice=[dict(id=p.place.id, name=p.place.name, language=LANGUAGES[p.place.lang], note=NOTES.get(p.place.id, "")) for p in self.practice],
                    saved=self.saved, rounds=[{k: r[k] for k in ("id", "target", "at", "done")} | dict(calls=list(r["calls"].values())) for r in self.rounds],
                    results=self.results(), before=self.brief and self.rounds and visit.page(self.brief, self.results()) or None, best=self.best(), summary=self.summary() if self.rounds else "", minutes=[PICK_UP // 60, LONGEST // 60])

    def card(self) -> dict:
        """One row of the history."""
        best = self.best()
        return dict(id=self.id, created=self.created, title=self.title(), step=self.step(), busy=self.busy, saved=len(self.saved), answer=best["title"] if best else "", kind=best["kind"] if best else "")

    def summary(self) -> str:
        """Plain text to copy or send."""
        best, rows = self.best(), self.results()
        if not best:
            return ""
        out = [self.title(), "", best["title"], best["detail"]]
        for kind, head in (("person", "Real people who took the call"), ("practice", "Practice owners (AI, not real offers)")):
            mine = [r for r in rows if r["kind"] == kind]
            if mine:
                out += ["", head + ":"]
            for r in mine:
                said = r["amount_text"] or status(r)
                extra = f", extra: {r['other_charges']}" if r["amount_text"] and (r["other_charges"] or "none").lower() != "none" else ""
                out.append(f"- {r['place']['name']}: {said}{extra}{'' if r['firm'] or not r['amount_text'] else ' (not promised)'}")
        return "\n".join(out).strip()


def status(r: dict) -> str:
    """How a call without a price ended, in a few words."""
    if r["available"] is False:
        return f"can't, but offered {r['instead']}" if r["instead"] else "can't do it"
    return r["outcome"]


def stored() -> list[Path]:
    return [p.parent for p in FOLDER.glob("*/search.json")] if FOLDER.exists() else []
