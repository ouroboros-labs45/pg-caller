// "Before you go": what to see, what to skip, and what to check yourself. Only what the calls stored.
// One thing per screen: verdict → a place's file (tea, Prove it) → side by side → what a month costs. The rest is behind a tap.
// Tea: confirmed on the call. Leaves: check this yourself. The user's own target comes from the search details, never from the page data.
import { h, api, rupees, spoken } from "./ui.js";
import { hear } from "./talk.js";

const TEA = "Tea · Confirmed on the call", LEAF = "Leaves · Check this yourself", NOBODY = "Didn’t say";
const TICKS = [["yes", "True"], ["no", "Not true"], ["cant", "Can’t tell"]], ASKED = [["yes", "Fine"], ["no", "Not fine"], ["cant", "Can’t tell"]];
const cap = t => t ? t[0].toUpperCase() + t.slice(1) : t;

function store(id) {
  const key = "byg:" + id; let all = {}; try { all = JSON.parse(localStorage[key] || "{}"); } catch {}
  return { get: k => all[k], set: (k, v) => { all[k] = v; try { localStorage[key] = JSON.stringify(all); } catch {} } };
}

/** The ▶ for one line of a call: its own recording, or for a practice call made only when tapped. */
function play(s, at) {
  if (!at) return null;
  const call = s.rounds[at.round]?.calls.find(c => c.id === at.place), line = call && spoken(call.lines, call.lang).find(l => l.n === at.n);
  if (!line || !(line.clip || call.kind === "practice")) return null;
  return hear(async () => line.clip || (await api(`searches/${s.id}/speech/${at.round}/${at.place}/${at.n}`, "POST")).clip, "");
}

/** The words at the top: the verdict, said once. */
export function verdictWords(s, short, slot) {
  const b = s.before, n = b.places.length, go = b.mode === "go", rows = Object.fromEntries(s.results.map(r => [r.place.id, r]));
  const lines = !b.see.length ? [`${n} ${n === 1 ? "place" : "places"}.`, "None is worth the trip yet."]
    : go ? [`${n} places. We know.`, `See ${b.see.length}.`] : [`${n} ${n === 1 ? "shop" : "shops"}. We know.`, `Book ${short(rows[b.see[0]].place.name)}.`];
  return [h("p", { class: "kick" }, go ? "Before you go" : "Before you book"), h("div", { class: "who" }, slot, h("h1", {}, lines[0])), h("p", { class: "verdict" }, lines[1]),
    h("p", { class: "below" }, "Hate calling? Good. We called."), b.practice && h("p", { class: "below" }, "Practice owners are AI, their prices are made up.")];
}

export function beforeYouGo(s, { short, callOf, acts, extra }) {
  const b = s.before, rows = Object.fromEntries(s.results.map(r => [r.place.id, r])), files = Object.fromEntries(b.places.map(p => [p.id, p]));
  const name = id => short(rows[id].place.name), price = r => r.to_compare ?? r.amount, ticks = store(s.id), go = b.mode === "go";
  const box = h("div", { class: "byg-flow" });
  const open = (screen, ...args) => { box.replaceChildren(...screen(...args).filter(Boolean)); box.scrollIntoView({ block: "start" }); };
  const back = () => h("button", { type: "button", class: "quiet back", onclick: () => open(home) }, "‹ All places");
  const voice = r => r.came_down ? `Said ${rupees(r.first_amount)}, took ${rupees(price(r))}.` : r.firm ? "Their first price, agreed." : "Named, not promised.";
  const placeRow = id => { const r = rows[id]; return h("button", { type: "button", class: "pick", onclick: () => open(file, id) },
    h("span", { class: "grow" }, h("b", {}, name(id)), h("small", {}, voice(r))), h("span", { class: "num" }, rupees(price(r))), h("span", { "aria-hidden": "true" }, "›")); };

  const home = () => [
    b.see.length > 0 && h("section", { class: "byg ink" }, h("p", { class: "kick" }, go ? "Go and see" : "Book"), b.see.map(placeRow)),
    b.skip.length > 0 && h("section", { class: "byg sun" }, h("p", { class: "kick" }, "Skip"),
      b.skip.map(x => h("button", { type: "button", class: "line", onclick: () => open(file, x.id) }, h("span", {}, name(x.id)), h("b", {}, x.why)))),
    h("div", { class: "byg-more" },
      b.places.filter(p => rows[p.id].amount).length > 1 && h("button", { type: "button", onclick: () => open(compare) }, "Side by side"),
      go && b.see.length > 0 && h("button", { type: "button", onclick: () => open(costs) }, "What a month really costs")),
    acts, ...extra];

  // one place: its price in that voice, tea with the line it was said in, then Prove it
  const file = id => { const f = files[id], r = rows[id];
    const tea = f.tea.map(t => h("li", {}, play(s, t.line) || h("i", { class: "dot" }), h("span", {}, cap(t.label)), h("b", {}, cap(t.text))));
    const checks = [...f.leaves.map(l => ({ ...l, level: LEAF })), ...f.nobody.map(x => ({ ...x, level: NOBODY, why: "" }))].slice(0, 5);
    const check = c => { const k = `${id}:${c.label}`, ticksBox = h("div", { class: "tick" }), note = h("p", { class: "small" });
      const draw = () => { const v = ticks.get(k); ticksBox.replaceChildren(...(c.level === NOBODY ? ASKED : TICKS).map(([val, t]) => h("button", { type: "button", "aria-pressed": String(v === val), onclick: () => { ticks.set(k, v === val ? null : val); draw(); } }, t)));
        note.textContent = c.level === LEAF && v === "yes" ? "You checked. Now it’s tea." : c.level === LEAF && v === "no" ? "You checked. We were wrong about this one." : ""; };
      draw(); return h("li", {}, h("span", { class: "lv" + (c.level === NOBODY ? " none" : "") }, c.level), h("p", { class: "q" }, cap(c.label)), c.why && h("p", { class: "small" }, c.why),
        (c.lines || []).length > 0 && h("div", { class: "heard" }, c.lines.map((at, i) => { const b = play(s, at); return b && h("span", {}, b, c.lines.length > 1 ? (i ? "Later" : "First") : "Hear it"); })), h("p", { class: "small" }, h("b", {}, "Check: "), c.test), ticksBox, note); };
    return [back(),
      h("section", { class: "byg ink" }, h("h2", { class: "big2" }, name(id)), r.amount && h("p", { class: "num huge2" }, rupees(price(r))), r.amount && h("p", { class: "soft" }, voice(r))),
      tea.length > 0 && h("section", { class: "byg" }, h("p", { class: "kick" }, TEA), h("ul", { class: "tea" }, tea)),
      checks.length > 0 && h("section", { class: "byg sun" }, h("h3", { class: "big2" }, "Prove it."), h("p", { class: "small" }, `${checks.length} ${checks.length === 1 ? "thing" : "things"} the phone couldn’t settle.`),
        h("ul", { class: "checks" }, checks.map(check)), h("p", { class: "small" }, "Visit as a normal customer. No recording, no going where you’re not let in, no pretending to be someone else.")),
      mine(s, r), h("button", { type: "button", class: "quiet", onclick: callOf(r) }, "Read the call")]; };

  // one detail across every place that gave a price: fits a phone, no wide table
  const compare = (label = "Price") => { const places = b.places.filter(p => rows[p.id].amount);
    const labels = ["Price", ...new Set(places.flatMap(p => p.tea.map(t => cap(t.label))).values())].filter(l => l !== "Visit time");
    const value = (p, l) => { if (l === "Price") { const r = rows[p.id]; return rupees(price(r)) + (r.firm ? "" : ", not promised"); }
      const t = p.tea.find(x => cap(x.label) === l); return t ? cap(t.text) : p.leaves.some(x => cap(x.label) === l) ? "Said two things" : "Didn’t say"; };
    return [back(), h("section", { class: "byg" }, h("h2", { class: "big2" }, "Side by side"),
      h("div", { class: "chips", role: "group", "aria-label": "Detail" }, labels.map(l => h("button", { type: "button", "aria-pressed": String(l === label), onclick: () => open(compare, l) }, l))),
      h("ul", { class: "across" }, places.map(p => { const v = value(p, label); return h("li", {}, h("span", {}, name(p.id)), h("b", { class: v === "Didn’t say" ? "mute" : "" }, v)); })))]; };

  // a month really costs: the price they said, plus your own travel if you type it. Empty is not counted
  const costs = () => { const travel = store(s.id + ":travel"), picks = b.see.map(id => rows[id]), sum = picks.map(() => h("b", { class: "num" }));
    const draw = () => picks.forEach((r, i) => { sum[i].textContent = rupees(price(r) + +(travel.get(r.place.id) || 0)) + (r.charges_clear === false ? " + extra" : ""); });
    const cells = picks.map((r, i) => h("label", {}, h("span", {}, name(r.place.id)), h("input", { type: "number", inputmode: "numeric", min: 0, placeholder: "Travel a month", value: travel.get(r.place.id) || "", oninput: e => { travel.set(r.place.id, e.target.value); draw(); } }), sum[i]));
    draw();
    return [back(), h("section", { class: "byg pink" }, h("h2", { class: "huge" }, h("span", {}, "What a month"), h("span", {}, "really costs.")), h("div", { class: "cost" }, cells),
      h("p", { class: "small" }, "The price they said, plus the travel you type. Leave it empty and it isn’t counted. Your travel stays on this phone."))]; };

  open(home); box.scrollIntoView = () => {}; const real = Element.prototype.scrollIntoView; queueMicrotask(() => { box.scrollIntoView = real; });
  return box;
}

/** Only you see this: your own starting number, read from what you typed, hidden once their price is already at or below it. Never shared. */
function mine(s, r) {
  const aim = s.details.budget;
  if (!aim || !r.amount || (r.to_compare ?? r.amount) <= aim) return null;
  return h("div", { class: "mine" }, h("p", { class: "kick" }, "Only you see this"), h("p", { class: "line" }, h("span", {}, "Start at"), h("b", {}, rupees(aim))));
}
