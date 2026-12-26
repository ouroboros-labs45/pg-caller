"""The shopkeeper game: the player is the owner, she bargains as on a real call, and the end says how much she took off."""
import asyncio

from caller import game as games
from caller import hunt as hunts
from tests.test_calls import Fake

BASE = dict(available="yes", item_1="included", other_charges="none")


def fake(*prices):
    f = Fake(*[BASE | dict(price=p) for p in prices], *[BASE | dict(price=prices[-1])] * 20)
    f.spent = 0.0
    return f


async def play(g, *replies):
    g.begin()
    for words in replies:
        await asyncio.sleep(0.05)
        if g.end:
            break
        g.say(words)
    for _ in range(200):
        if g.end:
            break
        g.say("Okay, final.")
        await asyncio.sleep(0.02)
    return g.end


def test_she_bargains_and_the_end_says_what_she_took_off(tmp_path, monkeypatch):
    monkeypatch.setattr(hunts, "RUNS", tmp_path)
    g = games.Game(fake(9500, 8800, 8000), real_time=False)
    end = asyncio.run(play(g, "It's 9500, food included.", "Okay, 8800.", "Fine, 8000, final."))
    assert end["first"] == 9500 and end["got"] and end["got"] < 9500
    assert end["off"] == 9500 - end["got"]
    assert end["line"] in ("Told you.", "Keep going.")
    said = [e for e in g.events if e["type"] == "line"]
    assert said[0]["who"] == "us" and any(e["who"] == "them" for e in said)
    assert g.events[-1]["type"] == "end"


def test_hanging_up_is_no_deal(tmp_path, monkeypatch):
    monkeypatch.setattr(hunts, "RUNS", tmp_path)
    g = games.Game(fake(9500), real_time=False)

    async def run():
        g.begin()
        await asyncio.sleep(0.05)
        g.hang_up()
        for _ in range(100):
            if g.end:
                break
            await asyncio.sleep(0.02)
        return g.end

    end = asyncio.run(run())
    assert end["got"] is None and end["line"].startswith("No deal")


def test_verdict_lines():
    assert games.verdict(10000, 8000, True)["line"] == "Told you."
    assert games.verdict(10000, 9500, True)["line"] == "Keep going."
    assert games.verdict(10000, 10000, True)["line"] == "You held. Most don’t."
    assert games.verdict(10000, None, False)["off"] == 0


def test_only_what_the_page_needs_is_kept_and_old_games_go():
    g = games.Game.__new__(games.Game)
    g.events, g.end = [], None
    g._seen(dict(type="line", n=0, who="us", text="Hello", lang="en-IN", rival={"name": "x"}, offer=1))
    g._seen(dict(type="sound", data="..."))
    assert g.events == [dict(type="line", n=0, who="us", text="Hello")]
    g.started = 0
    assert g.old()


def test_the_routes_start_answer_and_read_a_game(tmp_path, monkeypatch):
    import time
    import server
    from starlette.testclient import TestClient
    monkeypatch.setattr(hunts, "RUNS", tmp_path)
    monkeypatch.setenv("LIVE", "1")
    monkeypatch.setenv("SARVAM_API_KEY", "none")
    class Client:
        def __new__(cls, **_):
            f = fake(9500, 8500)
            f.http = type("H", (), {"aclose": staticmethod(lambda: asyncio.sleep(0))})()
            return f
    monkeypatch.setattr(server, "Sarvam", Client)
    monkeypatch.setattr(server, "games", {})
    with TestClient(server.app, base_url="http://localhost:8000") as web:
        g = web.post("/api/games").json()
        for _ in range(50):
            seen = web.get(f"/api/games/{g['id']}").json()
            if any(e["type"] == "line" for e in seen["events"]):
                break
            time.sleep(0.05)
        assert seen["events"][0]["type"] in ("state", "line")
        assert web.post(f"/api/games/{g['id']}", json=dict(hang_up=True)).json() == dict(ok=True)
        for _ in range(100):
            seen = web.get(f"/api/games/{g['id']}", params=dict(after=0)).json()
            if seen["over"]:
                break
            time.sleep(0.05)
        assert seen["over"] and seen["events"][-1]["type"] == "end"
        assert web.get("/api/games/nope").status_code == 404


def test_when_time_runs_out_her_best_price_counts_but_is_not_agreed():
    v = games.verdict(10000, 9000, False, timed_out=True)
    assert v["got"] == 9000 and v["off"] == 1000 and v["agreed"] is False and "not agreed" in v["line"]
    assert games.verdict(10000, 10000, False, timed_out=True)["got"] is None     # nothing came off: plain no deal
    assert games.verdict(10000, 9000, True)["agreed"] is True


def test_the_clock_starts_at_her_first_line_and_ends_the_call(monkeypatch):
    monkeypatch.setattr(games, "LIMIT", 0.05)
    line = games.PlayerLine(games.YOU)

    async def go():
        line.inbox.put_nowait("₹9,500 a month.")
        first = await line.hear()
        second = await line.hear()                 # nothing typed, the clock runs out
        return first, second
    first, second = asyncio.run(go())
    assert first[0] == "₹9,500 a month." and line.timed_out and line.hung_up and second[0].startswith("Sorry")
