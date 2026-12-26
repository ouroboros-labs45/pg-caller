// One answer first. Everything else comes after it.
import { h, icon, api, panel, copy, rupees, languages, spoken, unchecked } from "./ui.js";
import { face } from "./faces.js";
import { realPlaces } from "./places.js";
import { sharing } from "./card.js";
import { hear, readCall, tag, wire } from "./talk.js";
import { beforeYouGo, verdictWords } from "./before.js";

const cap = t => t ? t[0].toUpperCase() + t.slice(1) : t;
const none = t => /^none$/i.test(t || "");
const NOT_SAID = "Didn’t say", STATE = { included: "Included", extra: "Extra", none: "Not included" };

/** A question's short name as a person would write it: "Provide meals" is about "Meals". */
function plain(label) {
  if (/night|curfew|gate|latest time|time back/i.test(label) && /tim|clos|return|back/i.test(label)) return "Night timing";
  return cap(label.replace(/^(?:do |does |is |are )?(?:they |you |it |there )?(?:provides?|offers?|gives?|has|have|includes?|with|allows?|accepts?|takes?)\s+(?:an? |the |any )?(?=\S)/i, "").replace(/\s+(?:included|amount|details?)$/i, "")) || label;
}
function said(label, text) {
  const yes = /^(yes|no)\.?$/i.exec(text.trim())?.[1].toLowerCase(); if (!yes) return cap(text);
  const verb = [[/^includes?\b|\bincluded$/i, "Included"], [/^allows?\b/i, "Allowed"], [/^accepts?\b/i, "Accepted"]].find(([like]) => like.test(label))?.[1];
  return verb ? yes === "yes" ? verb : "Not " + verb.toLowerCase() : cap(yes);
}
const mustText = m => m.state === "extra" ? m.cost ? `${rupees(m.cost)} extra, counted in the price` : m.percent ? `${m.percent}% extra, counted in the price` : "Extra, amount not given" : STATE[m.state] || NOT_SAID;

/** Everything the user asked for has a line, also what was never answered. Then what such a price usually covers, and other charges. */
function facts(s, r) {
  const rows = [], add = (label, text) => { if (!rows.some(([k]) => k.toLowerCase() === label.toLowerCase())) rows.push([label, text || NOT_SAID]); };
  for (const m of r.must || []) add(plain(m.label), mustText(m));
  for (const a of s.plan.asks.filter(a => a.optional)) add(plain(a.label), r.answers[a.label] && said(a.label, r.answers[a.label]));
  const planned = new Set(s.plan.asks.map(a => a.label));                          // and what you added during the call
  for (const n of s.rounds[r.round]?.calls.find(c => c.id === r.place.id)?.nudges || []) if (n.kind === "ask" && !planned.has(n.label)) add(plain(n.label), r.answers[n.label] ? said(n.label, r.answers[n.label]) : n.state === "left_out" && "Not asked");
  for (const x of s.plan.left_out) if (!x.text && !/^(About you|Why they)/.test(x.label)) add(plain(x.label), "Not asked");
  for (const u of r.usual || []) add(u.label, u.state === "none" ? "Not offered" : STATE[u.state]);
  if (r.amount) add("Other charges", none(r.other_charges) ? "None" : r.other_charges && cap(r.other_charges) + (r.to_compare > r.amount ? ", counted in the price" : r.charges_clear === false ? ", amount not clear" : ""));
  return rows;
}
const factList = rows => [h("dl", { class: "facts" }, rows.map(([k, v]) => h("div", { class: v === NOT_SAID ? "unsaid" : "" }, h("dt", {}, k), h("dd", {}, v === "Included" && icon("tick"), v)))),
  rows.some(([, v]) => v === NOT_SAID) && h("p", { class: "small mute" }, "Ask about what they didn’t say before you pay.")];

const WHY = { "they hung up": "They hung up before saying yes", "in progress": "Time ran out before they said yes", "you stopped this call": "You stopped the call before they said yes", "the call broke": "The call broke off before they said yes", "too high, so we left it": "It was too high, so your caller left it" };
/** Why a place did not win although its price may be lower: a few words for beside the price, and a sentence. */
function behind(s, r, won) {
  if (!r.amount) return null;
  const lacks = (r.must || []).filter(m => m.state !== "included" && !(m.state === "extra" && (m.cost || m.percent))).map(m => plain(m.label).toLowerCase());
  if (r.kind !== won?.kind && won) return { tag: r.kind === "practice" ? "Practice" : "Real person", why: r.kind === "practice" ? "Made-up price, not a real offer" : "" };
  if (!r.covers_all && (!won || won.covers_all)) return { tag: lacks.length ? `Without ${lacks.join(", ")}` : "Not everything", why: r.firm ? "Agreed, but you asked for " + (lacks.join(", ") || "more") : "Not promised either" };
  if (!r.firm) return { tag: "Not promised", why: WHY[r.outcome] || "No clear yes when the price was read back" };
  if (r.charges_clear === false) return { tag: "Plus an extra", why: `${cap(r.other_charges || "An extra charge")}, amount not clear` };
  return null;
}

/** One flat line: from the lowest to the highest first price, and where the best one ended. */
function range(rows, won, end, name) {
  const firsts = rows.filter(r => r.kind === won.kind && r.first_amount).map(r => r.first_amount), lo = Math.min(...firsts), hi = Math.max(...firsts);
  if (firsts.length < 2 || lo === hi) return null;
  const from = Math.min(lo, end), to = Math.max(hi, end), at = n => (n - from) / (to - from) * 100;
  return h("figure", { class: "range" }, h("figcaption", {}, "What these places asked at first"),
    h("div", { class: "span", role: "img", "aria-label": `First prices from ${rupees(lo)} to ${rupees(hi)}. ${name} ended at ${rupees(end)}.` }, h("i", { style: `left:${at(lo)}%;right:${100 - at(hi)}%` }), h("b", { style: `--at:${at(end)}` }, h("span", {}, rupees(end)))),
    h("p", { class: "ends", "aria-hidden": "true", style: `margin-left:${Math.min(at(lo), 60)}%;margin-right:${100 - at(hi)}%` }, h("span", {}, rupees(lo), h("small", {}, "lowest")), h("span", {}, rupees(hi), h("small", {}, "highest"))));
}

/** They said one thing first and another later: both moments, to read and to hear. */
function changes(s, r) {
  const moment = (when, n, round = r.round) => { const call = s.rounds[round]?.calls.find(c => c.id === r.place.id), lines = call ? spoken(call.lines, call.lang) : [], l = lines.find(l => l.n === n); return l && h("div", { class: "moment" }, h("p", { class: "mute small" }, when), h("p", { lang: l.code }, l.text), l.en && l.en.trim() !== l.text.trim() && h("p", { class: "mute", lang: "en" }, l.en),
    (l.clip || r.kind === "practice") && hear(async () => l.clip || (await api(`searches/${s.id}/speech/${round}/${r.place.id}/${n}`, "POST")).clip)); };
  return (r.changed || []).map(c => h("details", { class: "changed" }, h("summary", {}, h("span", {}, h("b", {}, plain(c.what)), `First said ${c.before}, later said ${c.after}`), icon("next")), moment("First", c.n_before, c.r_before ?? r.round), moment("Later", c.n_after, c.r_after ?? r.round)));
}

/** The answer read out, in the language of the person who asked. Made when it is asked for. */
function aloud(s) {
  const pick = h("select", { class: "lang", "aria-label": "Language to listen in" }, Object.entries(languages.names).map(([k, v]) => h("option", { value: k }, unchecked(k) ? `${v} (new)` : v)));
  pick.value = "en-IN"; try { if (languages.names[localStorage.lang]) pick.value = localStorage.lang; } catch {}
  return h("div", { class: "aloud" }, hear(async () => (await api(`searches/${s.id}/aloud`, "POST", { lang: pick.value })).clip, "Listen to the answer"), pick);
}

export function result(s, { short, live, onCalls, onSaved }) {
  const rows = s.results, best = s.best, won = best && rows.find(r => r.place.id === best.place), priced = won?.amount;
  const callOf = r => { const c = s.rounds[r.round].calls.find(c => c.id === r.place.id); return () => readCall(s, r.round, c, short(c.name)); };
  const slot = h("div", { class: "slot" }), total = r => r.to_compare ?? r.amount, per = r => r.amount_text.replace(/^[^\d₹]*₹?[\d,]+\s*/, "");
  const off = priced ? Math.max(0, won.first_amount - total(won)) : 0, name = won && short(won.place.name);

  const mine = s.details.own_quote && /[^.]*quote you already have[^.]*\./.exec(best?.detail || "")?.[0].trim().replace(/^That is /, "");
  const words = priced ? [
    h("div", { class: "who" }, slot, h("h1", {}, won.firm ? name : h("span", {}, name, h("small", {}, "Lowest price named, not promised")))),
    h("p", { class: "total" }, rupees(total(won)), h("small", {}, per(won))),
    h("p", { class: "below" }, off > 0 ? [h("s", {}, rupees(won.first_amount)), ` ${rupees(off)} less than they first asked `] : "Their first price ", tag(won.kind)),
    won.for_all_text && h("p", { class: "below" }, won.for_all_text),
    mine && h("p", { class: "below" }, cap(mine)),
  ] : [won && h("div", { class: "who" }, slot, h("h1", {}, name)), h("h1", { class: won ? "plain" : "" }, best ? best.title : "No call was finished."), best && h("p", { class: "below" }, tag(best.kind))];

  const again = rows.filter(r => r.to_compare && r.available), share = async () => {
    if (priced) return sharing({ title: s.title, per: per(won), off, first: won.first_amount, practice: won.kind === "practice", rows: [won, ...rows.filter(r => r !== won && r.kind === won.kind && r.available)].map(r => ({ id: r.place.id, kind: r.kind, name: short(r.place.name), price: r.amount ? total(r) : null, why: r !== won && r.amount && total(r) < total(won) ? behind(s, r, won)?.tag : "" })) }, s.summary);
    if (navigator.share) return navigator.share({ title: s.title, text: s.summary }).catch(() => {});
    copy(s.summary, "Copied, ready to paste");
  };
  const why = !priced && (rows.length ? best?.detail : "The calls ended before anyone answered.");
  const rest = rows.filter(r => r !== won), offers = rest.filter(r => r.available && (r.amount || !s.details.ask_price)), no = rest.filter(r => !offers.includes(r));
  const groups = [["Real people", "person"], ["Practice owners", "practice"]].map(([t, k]) => [t, offers.filter(r => r.kind === k)]).filter(g => g[1].length);
  const asked = rows.map(r => [short(r.place.name), [...new Set((r.asked_you || []).map(q => (q.match(/[^.!?]*\?/g) || [q]).join(" ").trim()))]]).filter(a => a[1].length);      // only the question, not all they said
  const reply = won?.reply;

  const offer = r => { const b = behind(s, r, won); return h("li", {}, h("details", {}, h("summary", {}, face(r.place.id, r.kind, r.place.name), h("span", { class: "grow" }, h("b", {}, short(r.place.name)), h("small", {}, !r.amount ? "Said yes" : b ? b.why : "Agreed")), r.amount && h("span", { class: "cost" }, r.came_down && h("s", {}, rupees(r.first_amount)), h("b", {}, rupees(total(r))), r.count && h("small", {}, "each"), b && h("small", { class: "why" }, b.tag))),
    h("div", { class: "stack" }, factList(facts(s, r)), changes(s, r), h("button", { type: "button", class: "quiet", onclick: callOf(r) }, "Read the call")))); };

  const acts = h("div", { class: "acts" }, best?.place && h("button", { type: "button", class: "main", onclick: async e => { const b = e.currentTarget; b.setAttribute("aria-busy", "true"); await share(); b.removeAttribute("aria-busy"); } }, icon("share"), "Share"), live && again.length > 0 && s.rounds.length < 5 && h("button", { type: "button", onclick: () => bargain(s, again, total, short, onCalls) }, "Bargain again"));
  const ring = h("button", { type: "button", class: "whom", onclick: () => realPlaces(s, onSaved) }, h("span", {}, h("b", {}, "Ring real places yourself"), h("small", {}, "Numbers near you, in Hyderabad")), icon("next"));
  if (s.before?.places.length && rows.some(r => r.amount))       // the Before-you-go page replaces the old answer: each thing said once
    return { words: verdictWords(s, short, slot), body: [beforeYouGo(s, { short, callOf, acts, extra: [best && aloud(s), ring] })], slot, win: won?.place.id, happy: won?.firm };
  const body = [
    h("p", { class: "label" }, s.title),
    why && h("p", {}, why),
    best && aloud(s),
    won && factList(facts(s, won)),
    won && changes(s, won),
    priced && range(rows, won, total(won), name),
    reply && h("blockquote", {}, h("p", { lang: "mul" }, `“${reply.said}”`), reply.en && reply.en !== reply.said && h("p", { class: "en" }, reply.en), h("footer", {}, `${name}, when the price was read back `, reply.clip && hear(async () => reply.clip))),
    h("div", { class: "acts" }, best?.place && h("button", { type: "button", class: "main", onclick: async e => { const b = e.currentTarget; b.setAttribute("aria-busy", "true"); await share(); b.removeAttribute("aria-busy"); } }, icon("share"), "Share"), live && again.length > 0 && s.rounds.length < 5 && h("button", { type: "button", onclick: () => bargain(s, again, total, short, onCalls) }, "Bargain again"), won && h("button", { type: "button", class: "quiet", onclick: callOf(won) }, "Read the call"),
      !rows.some(r => r.available) && h("a", { class: "button main", href: "#/" }, "Try another request")),
    best?.kind === "practice" && h("p", { class: "small mute" }, "Practice owners are AI and their prices are made up. This is not a real offer."),
    (offers.length > 0 || no.length > 0) && h("details", { class: "rest", open: !won || matchMedia("(min-width:900px)").matches || priced && offers.some(r => r.amount && total(r) < total(won)) }, h("summary", {}, h("span", {}, won ? `The other ${rest.length === 1 ? "place" : rest.length + " places"}` : "What each one said"), icon("next")),
      groups.map(([t, g]) => [groups.length > 1 && h("h3", {}, t), h("ul", { class: "offers" }, g.map(offer))]),
      no.length > 0 && h("ul", { class: "offers no" }, no.map(r => h("li", {}, h("button", { type: "button", onclick: callOf(r) }, face(r.place.id, r.kind, r.place.name), h("span", { class: "grow" }, h("b", {}, short(r.place.name)), h("small", {}, r.available === false && r.instead ? `Can’t, but offered ${r.instead}` : wire.ended(r.outcome)))))))),
    asked.length > 0 && h("section", { class: "stack" }, h("h3", {}, "They asked, and it didn’t know"), h("ul", { class: "plainlist" }, asked.map(([n, all]) => h("li", {}, h("b", {}, n), all.map(q => h("div", { class: "mute" }, q)))))),
    h("button", { type: "button", class: "whom", onclick: () => realPlaces(s, onSaved) }, h("span", {}, h("b", {}, "Ring real places yourself"), h("small", {}, "Numbers near you, in Hyderabad")), icon("next")),
  ];
  return { words, body, slot, win: won?.place.id, happy: won?.firm };
}

/** Ring them back with a new number. */
function bargain(s, rows, total, short, onCalls) {
  const cheapest = Math.min(...rows.map(total)), limit = s.plan.limit ?? (s.details.limit || Infinity), each = s.plan.count ? " each" : "", step = cheapest >= 5000 ? 100 : cheapest >= 1000 ? 50 : cheapest >= 200 ? 10 : 1;
  const most = Math.min(cheapest, limit) - 1, least = Math.max(1, Math.round(cheapest * .6 / step) * step), round = n => Math.min(most, Math.max(least, Math.round(n / step) * step));
  let target = round(cheapest * .93); const chosen = new Set(rows.map(r => r.place.id));
  panel("Bargain again", close => {
    const big = h("output", { class: "target" }), off = h("p", { class: "mute" }), slide = h("input", { type: "range", min: least, max: most, step: 1, "aria-label": "New price to aim for" }), wrong = h("p", { class: "error", role: "alert", hidden: true }), go = h("button", { class: "main big" });
    const draw = () => { big.textContent = rupees(target) + each; slide.value = target; slide.setAttribute("aria-valuetext", rupees(target)); slide.style.setProperty("--at", `${(target - least) / (most - least) * 100}%`); off.textContent = `${rupees(cheapest - target)} below the best price so far. They may be told this number.`; go.textContent = chosen.size ? `Ring ${chosen.size === 1 ? "it" : chosen.size} back` : "Choose who to ring"; go.disabled = !chosen.size; };
    const move = by => () => { target = round(target + by); draw(); };
    slide.oninput = () => { target = round(+slide.value); draw(); }; draw();
    return h("form", { class: "stack loose", onsubmit: async e => { e.preventDefault(); go.disabled = true; go.setAttribute("aria-busy", "true"); wrong.hidden = true;
      try { const next = await api(`searches/${s.id}/again`, "POST", { target, places: [...chosen] }); close(); onCalls(next); } catch (x) { wrong.textContent = x.message; wrong.hidden = false; } go.disabled = false; go.removeAttribute("aria-busy"); } },
      h("div", { class: "aimfor" }, h("button", { type: "button", class: "round", "aria-label": "Lower", onclick: move(-step) }, "−"), big, h("button", { type: "button", class: "round", "aria-label": "Higher", onclick: move(step) }, "+")), slide, off,
      h("ul", { class: "people" }, rows.map(r => h("li", {}, h("label", {}, face(r.place.id, r.kind, r.place.name), h("span", { class: "grow" }, h("b", {}, short(r.place.name)), h("small", {}, rupees(total(r)))), h("input", { type: "checkbox", class: "switch", checked: true, onchange: e => { e.target.checked ? chosen.add(r.place.id) : chosen.delete(r.place.id); draw(); } }))))),
      rows.some(r => r.kind === "person") && h("p", { class: "small mute" }, "A real person gets a new link."), wrong, go);
  });
}
