# Shopkeeper game, practice version: plan

**What it is:** "Try her yourself." You play the PG owner, and our caller rings you and bargains, the same way she does on real calls. It takes about a minute, all typed, nothing spoken, so it costs very little.

**What the player does**
1. On the answer page or home page: tap "Try her yourself". The game card says: *You own a PG room in Ameerpet with food. Don't let her bring you down.*
2. She opens the call. You type replies (or tap a ready one: "₹9,500, food included", "Not less than that", "Okay, final"). She asks what's included, reacts and pushes, the same way as on real calls.
3. You can hang up any time.

**How it ends**
- She gets a price you agree to, she walks away, you hang up, or the turn limit is reached (the same end rules as a real call).
- End screen: your first price struck through, the price she got, and how much she took off in big type ("She took ₹1,700 off."). One dry line, chosen from the result:
  - she took 15% or more off: "Told you."
  - some off: "Keep going." (it's a game, play again)
  - nothing off, or no deal: "You held. Most don't."
- "Play again" and "Back". Nothing is saved after the page closes, and no share card in this version.

**What we reuse, without touching agent.py or the files the limit fix touches**
- `Hunt` + `Call` exactly as they are, with the PG example brief (`caller/examples.py`), so she behaves exactly like on real calls.
- A new `PlayerLine` (in a new `caller/game.py`), shaped like `TextLine`: `say()` stores her line, `hear()` waits for the player's typed reply (silent after 60 s = hung up). `knows_ai = True`, so she's honest that she's an AI.
- Events from `Hunt.tell` go into a list the page polls. Three small routes in their own router: start, say, read. server.py only gains the `include_router` line, plus the same per-visitor spending hold as other written calls.
- Page: new `app/game.js` using `ui.js` helpers and the calm pink look; her lines are shown with romanised Hindi via `roman.js` when the game is in Hindi (English first).

**Smallest version for 27 Dec 18:00:** English only, typed, start to finish with an end screen, tests that use a fake model (no paid runs). Hindi, voice and a share card come after, if time allows.
**Not in this version:** voice, scores saved anywhere, leaderboards, real places.
