"use strict";
/* The UFC pages. Same rules as app.js: text only, never HTML. The sums are the ones in footcast/ufc.py. */
const UfcSums = (() => {
  const sig = z => 1 / (1 + Math.exp(-z));
  /* fighters are lists of facts in the order of `facts`; an unknown height, reach or age means no known gap */
  function gaps(D, a, b) {
    const g = {}, i = k => D.facts.indexOf(k), old = f => f[i("age")] == null ? null : Math.max(f[i("age")] - 34, 0);
    D.facts.forEach((k, n) => { g[k] = a[n] == null || b[n] == null ? 0 : a[n] - b[n]; });
    g.debut = (a[i("fights")] === 0) - (b[i("fights")] === 0);
    g.old = old(a) == null || old(b) == null ? 0 : old(a) - old(b);
    return g;
  }
  /* how much each fact adds to the first fighter's side */
  function pulls(D, a, b) {
    const g = gaps(D, a, b);
    return Object.fromEntries(Object.entries(D.sums.win).map(([k, w]) => [k, w * g[k]]));
  }
  const chance = (D, a, b) => sig(Object.values(pulls(D, a, b)).reduce((x, y) => x + y, 0));
  /* if the first fighter wins: chances of knockout, submission, decision */
  function how(D, a, b, size, women, five) {
    const E = D.sums.end, f = (l, k) => l[D.facts.indexOf(k)];
    const v = E.names.map(k => k === "size" ? size || 165 : k === "women" ? +women : k === "five" ? +five : k.startsWith("own_") ? f(a, k.slice(4)) ?? 0 : f(b, k.slice(4)) ?? (k === "his_age" ? 31 : 0));
    const z = E.weights.map((w, i) => Math.exp(E.start[i] + w.reduce((s, x, j) => s + x * v[j], 0))), t = z.reduce((x, y) => x + y, 0);
    return z.map(x => x / t);
  }
  function fight(D, a, b, size, women, five) {
    const p = chance(D, a, b);
    return { p, end: [...how(D, a, b, size, women, five).map(x => x * p), ...how(D, b, a, size, women, five).map(x => x * (1 - p))] };
  }
  return { pulls, chance, fight };
})();

const Ufc = h => {
  const { $, el, fill, pct, bar, line, table, fold, S } = h, HOW = ["knockout", "submission", "decision"];
  let D = null, failed = false;
  const V = { bout: null, event: null, a: "", b: "", folds: new Set() };
  const fact = (f, k) => f[D.facts.indexOf(k)];
  const day = (t, o) => new Date(t + ":00Z").toLocaleString([], o);
  const last = n => { const w = n.split(" "); return w.length > 1 && /^(jr|sr|ii|iii)\.?$/i.test(w[w.length - 1]) ? w.slice(-2).join(" ") : w.slice(1).join(" ") || n; };
  const sure = p => p >= 0.75 ? "Very likely" : p >= 0.65 ? "Likely" : p >= 0.55 ? "Favourite, but it could go either way" : "Slight edge only";
  const slug = b => `${b.a} v ${b.b}`.normalize("NFKD").toLowerCase().replace(/[^a-z0-9]+/g, "-");
  const bouts = () => D.events.flatMap(e => e.bouts.map(b => [e, b]));
  const since = e => (Date.now() - new Date(e.start + ":00Z")) / 36e5;

  async function load() {
    if (D || failed) return !!D;
    try {
      const r = await fetch("ufc.json");
      if (!r.ok) throw new Error(r.status);
      D = await r.json();
    } catch { failed = true; }
    return !!D;
  }

  /* Results on the night, from the same public feed as the football scores. Only who won, how and when are read. */
  async function live() {
    if (!D) return false;
    const on = D.events.filter(e => since(e) > -0.2 && since(e) < 30 && e.bouts.some(b => !b.now || !b.now.done));
    let changed = false;
    for (const e of on) {
      let events;
      try {
        const r = await fetch(`https://site.api.espn.com/apis/site/v2/sports/mma/ufc/scoreboard?dates=${e.start.slice(0, 10).replace(/-/g, "")}`, { credentials: "omit", referrerPolicy: "no-referrer", cache: "no-store" });
        if (!r.ok) continue;
        events = (await r.json()).events || [];
      } catch { continue; }
      for (const c of events.flatMap(x => x.competitions || [])) {
        const b = e.bouts.find(z => z.id === String(c.id));
        if (!b) continue;
        try {
          const t = c.status.type, two = [...c.competitors].sort((x, y) => x.order - y.order), done = t.state === "post" && t.completed === true;
          if (!done && t.state !== "in") continue;
          if (fold(two[0].athlete.displayName) !== fold(b.a)) two.reverse();
          const won = two[0].winner === true ? 0 : two[1].winner === true ? 1 : null, said = (c.details || []).map(d => String((d.type || {}).text)).find(x => x.startsWith("Unofficial Winner")) || "";
          const now = { done, won, how: /kotko/i.test(said) ? "knockout" : /subm/i.test(said) ? "submission" : /decision/i.test(said) ? "decision" : "", round: Math.min(5, Math.max(1, +c.status.period || 1)) };
          if (JSON.stringify(now) !== JSON.stringify(b.now)) { b.now = now; changed = true; }
        } catch { /* not a shape we know */ }
      }
    }
    return changed;
  }

  const most = end => end.indexOf(Math.max(...end));
  const ended = (n, b) => n.won == null ? "No winner" : `${n.won ? b.b : b.a} won${n.how ? ` by ${n.how}` : ""}${n.how === "decision" ? "" : `, round ${n.round}`}`;
  function row(b, onclick) {
    const up = b.p >= 0.5, p = Math.max(b.p, 1 - b.p), n = b.now, done = n && n.done, right = done && n.won != null && (n.won === 0) === up, w = up ? b.a : b.b;
    const one = (name, q, win) => el("span", { class: win ? "w" : null }, el("em", {}, name), el("i", {}, pct(q)));
    const head = done && n.won != null ? [el("b", { class: right ? "yes" : "no" }, right ? "Right" : "Wrong"), el("small", {}, `Picked ${last(w)}`)] : done ? [el("b", { class: "dim" }, "Draw"), el("small", {}, "or no contest")]
      : [el("b", { class: p < 0.55 ? "dim" : null }, p < 0.55 ? "Close" : pct(p)), el("small", {}, p < 0.55 ? "either could win" : `${last(w)} win`)];
    return el(onclick ? "button" : "div", { class: "mt ft", ...(onclick ? { type: "button", onclick } : {}) }, el("span", { class: "tm" }, one(b.a, b.p, done ? n.won === 0 : up && p >= 0.55), one(b.b, 1 - b.p, done ? n.won === 1 : !up && p >= 0.55)),
      el("span", { class: "pk" }, head), el("span", { class: n && !done ? "at on" : "at" }, n && !done ? `On now, round ${n.round}` : done ? ended(n, b) : b.kind ? `${b.kind}${b.rounds === 5 ? ", 5 rounds" : ""}` : b.note || ""));
  }
  function drawList() {
    const list = D.events.filter(e => since(e) < 30);
    fill($("cards"), list.length ? list.map((e, i) => {
      const body = el("div", { class: "list" }, e.bouts.map(b => row(b, () => open(e, b)))), sub = `${day(e.start, { weekday: "long", day: "numeric", month: "long", hour: "numeric", minute: "2-digit" })}${e.place ? `, ${e.place}` : ""}`;
      return i ? el("details", { class: "fold", ...(V.folds.has(e.id) ? { open: "" } : {}), ontoggle: x => V.folds[x.target.open ? "add" : "delete"](e.id) }, el("summary", {}, e.name, el("small", {}, day(e.start, { day: "numeric", month: "short" }))), el("p", { class: "note" }, sub), body) : el("section", { class: "first" }, el("h3", { class: "day" }, e.name), el("p", { class: "note gap1" }, `First fight ${sub}`), body);
    }) : el("p", {}, "No fight cards are out yet. They usually appear a few weeks ahead."));
  }
  const open = (e, b) => h.visit(() => { V.event = e; V.bout = b; h.go("game"); });

  /* why: the facts that pull hardest towards each fighter, each put in words that the numbers back up */
  function reasons(A, B) {
    const pull = UfcSums.pulls(D, A.f, B.f), out = [], two = k => [fact(A.f, k), fact(B.f, k)], f1 = x => x.toFixed(1);
    const say = (keys, k, text) => {
      const size = keys.reduce((s, z) => s + (pull[z] || 0), 0), [x, y] = two(k), a = size > 0;
      if (x == null || y == null || Math.abs(size) < 0.05) return;
      const t = text(a ? A : B, a ? B : A, a ? x : y, a ? y : x);
      if (t) out.push({ size: Math.abs(size), a, t });
    };
    const fresh = [A, B].map(z => fact(z.f, "fights") === 0);
    say(["age", "old"], "age", (u, v, x, y) => y - x >= 1 ? `${u.n} is ${Math.round(y - x) || 1} ${Math.round(y - x) > 1 ? "years" : "year"} younger (${Math.floor(x)} against ${Math.floor(y)}). Age matters a lot in this sport.` : null);
    say(["elo", "form"], "elo", (u, v, x, y) => x > y ? `${u.n} has the better UFC results so far.` : null);
    say(["opp"], "opp", (u, v, x, y) => x > y ? `${u.n} has faced tougher opponents.` : null);
    if (!fresh[0] && !fresh[1]) {
      say(["land"], "land", (u, v, x, y) => x > y ? `${u.n} lands more: ${f1(x)} clean strikes a minute against ${f1(y)}.` : null);
      say(["absorb"], "absorb", (u, v, x, y) => x < y ? `${u.n} gets hit less: ${f1(x)} clean strikes a minute against ${f1(y)}.` : null);
      say(["koed"], "koed", (u, v, x, y) => x < y ? `${v.n} has been knocked down more often.` : null);
      say(["td_def"], "td_def", (u, v, x, y) => x > y ? `${u.n} is harder to take down.` : null);
      say(["ctrl", "td"], "ctrl", (u, v, x, y) => x > y ? `${u.n} usually controls more of the wrestling.` : null);
    }
    say(["debut"], "fights", (u, v, x, y) => y === 0 ? `It's ${v.n}'s first UFC fight, and newcomers lose more often than not.` : null);
    say(["reach"], "reach", (u, v, x, y) => x - y >= 1 ? `${u.n} has ${Math.round(x - y)} ${Math.round(x - y) > 1 ? "inches" : "inch"} more reach.` : null);
    say(["layoff"], "layoff", (u, v, x, y) => y - x > 0.5 ? `${v.n} hasn't fought for ${Math.round(y * 12)} months.` : null);
    return out.sort((x, y) => y.size - x.size);
  }
  const ends = (A, B, r) => HOW.flatMap((w, i) => [[`${A.n} by ${w}`, r.end[i], ""], [`${B.n} by ${w}`, r.end[i + 3], "a"]]).sort((x, y) => y[1] - x[1]);
  const rec = r => r[1] ? `${r[1]} UFC ${r[1] === 1 ? "fight" : "fights"}, ${r[0]} won` : "First UFC fight";
  /* everything about one fight, used by the fight page and by Compare */
  function details(box, A, B, r, d) {
    const up = r.p >= 0.5, l = reasons(A, B), pro = l.filter(x => x.a === up).slice(0, d ? 6 : 3), con = l.filter(x => x.a !== up).slice(0, d ? 6 : 2), e = ends(A, B, r), sum = i => r.end[i] + r.end[i + 3], W = up ? A : B;
    const ul = x => el("ul", { class: "why" }, x.map(z => el("li", {}, z.t))), val = (k, fn) => [A, B].map(z => fact(z.f, k) == null ? "Unknown" : fn(fact(z.f, k))), ft = x => `${Math.floor(x / 12)}'${Math.round(x % 12)}"`;
    const thin = [A, B].filter(z => z.r[1] < 3);
    fill(box, el("section", { class: "cols" }, el("div", {}, el("h2", {}, `Why ${W.n}`), pro.length ? ul(pro) : el("p", { class: "note" }, "There's very little between these two."), con.length ? [el("h3", {}, "What could go wrong"), ul(con)] : null,
        thin.length ? el("p", { class: "note" }, `${thin.map(z => z.n).join(" and ")} ${thin.length > 1 ? "have" : "has"} fewer than three UFC fights, so there's less to go on. Fights outside the UFC aren't in the data.`) : null),
      el("div", {}, el("h2", {}, "How it ends"), el("ul", { class: "rows" }, line("Most likely", `${e[0][0]}, ${pct(e[0][1])}`), line("Goes to the judges", pct(sum(2))), line("Ends by knockout", pct(sum(0))), line("Ends by submission", pct(sum(1)))))),
    d ? el("section", { class: "cols" }, el("div", {}, el("h3", {}, "Every way to win"), el("div", { class: "bars" }, e.map(([n, p, c]) => bar(n, p, c)))),
      el("div", {}, el("h3", {}, "Side by side"), el("div", { class: "scroll" }, table(["", A.n, B.n], [["Age", ...val("age", x => String(Math.floor(x)))], ["Height", ...val("height", ft)], ["Reach", ...val("reach", x => `${Math.round(x)}"`)], ["UFC record", ...[A, B].map(z => `${z.r[0]} of ${z.r[1]} won`)],
        ["Strikes landed a minute", ...val("land", x => x.toFixed(1))], ["Strikes taken a minute", ...val("absorb", x => x.toFixed(1))], ["Takedowns per 15 min", ...val("td", x => x.toFixed(1))], ["Takedowns stopped", ...val("td_def", pct)], ["Rating", ...val("elo", x => String(Math.round(x * 100)))]])),
        el("p", { class: "note gap2" }, "Recent fights count more, and fighters with little cage time are pulled towards the average."))) : null);
  }
  function hero(box, A, B, r, top, n) {
    const up = r.p >= 0.5, p = Math.max(r.p, 1 - r.p), W = up ? A : B, done = n && n.done, right = done && n.won != null && (n.won === 0) === up;
    const side = z => el("div", {}, el("h3", {}, z.n), el("small", {}, rec(z.r)));
    fill(box, el("div", {}, n && !done ? el("span", { class: "onair" }, `On now, round ${n.round}`) : top), el("div", { class: "vs" }, side(A), el("div", { class: "versus" }, "v"), side(B)),
      done ? [el("div", { class: "big say" }, n.won == null ? "No winner" : right ? "We called it" : "We got this one wrong"), el("p", { class: "conf" }, ended(n, { a: A.n, b: B.n }))]
        : [el("div", { class: "big say" }, p < 0.55 ? "Too close to call" : `${W.n} to win`), el("p", { class: "conf" }, p < 0.55 ? `${W.n} has a slight edge` : `${pct(p)} chance. ${sure(p)}`)],
      el("div", { class: "wdl two", role: "img", "aria-label": `${A.n} ${pct(r.p)}, ${B.n} ${pct(1 - r.p)}` }, [r.p, 1 - r.p].map(x => el("span", { css: { flex: `${x} 1 0` } }, pct(x)))),
      el("div", { class: "key" }, el("span", {}, A.n), el("span", {}, B.n)), n && !done ? el("p", { class: "conf bk" }, "These are the chances from before the fight.") : null);
  }
  function drawFight() {
    const { event: e, bout: b } = V, A = { n: b.a, f: b.fa, r: b.ra }, B = { n: b.b, f: b.fb, r: b.rb };
    hero($("fhero"), A, B, b, `${b.kind}, ${b.rounds} rounds. ${day(e.start, { weekday: "short", day: "numeric", month: "short" })}`, b.now);
    details($("fbody"), A, B, b, S.mode === "detailed");
  }

  /* ---------- compare any two ---------- */
  const who = k => { const p = D.people[k]; return p && { k, n: p[0], f: p[1], size: p[2], r: p[3], w: D.women.includes(k) }; };
  function find(t) {
    const q = fold(t).replace(/[^a-z ]/g, " ").replace(/\s+/g, " ").trim(), all = Object.entries(D.people);
    const hit = fn => all.filter(([, p]) => fn(fold(p[0]).replace(/[^a-z ]/g, " ").replace(/\s+/g, " ").trim())).sort((x, y) => y[1][3][1] - x[1][3][1]);
    if (!q) return null;
    const l = [n => n === q, n => n.split(" ").slice(1).join(" ") === q, n => n.startsWith(q), n => ` ${n} `.includes(` ${q} `), n => n.includes(q)].map(hit).find(x => x.length);
    return l ? l[0][0] : null;
  }
  function drawCompare() {
    if (!$("names").childElementCount) $("names").replaceChildren(...Object.values(D.people).map(p => p[0]).sort().map(n => el("option", { value: n })));
    const A = who(V.a), B = who(V.b);
    if (!A || !B) return;
    $("f-a").value = A.n; $("f-b").value = B.n;
    const size = Math.max(A.size || 0, B.size || 0) || null, far = A.size && B.size && Math.abs(A.size - B.size) > 20;
    $("fhelp").textContent = A.w !== B.w ? "Men and women don't fight each other in the UFC, so there's nothing to learn this from. Pick two from the same division." : far ? `They're listed ${Math.abs(A.size - B.size)} lbs apart. The prediction ignores that gap, so don't trust it much.` : "";
    if (A.w !== B.w) { fill($("fcmp")); return; }
    const r = UfcSums.fight(D, A.f, B.f, size, A.w, false), box = el("div", { class: "pitch cage inset" }), rest = el("div", {});
    hero(box, A, B, r, "A what-if fight, 3 rounds");
    details(rest, A, B, r, S.mode === "detailed");
    fill($("fcmp"), box, rest);
  }
  function compare() {
    const a = find($("f-a").value), b = find($("f-b").value), miss = [["f-a", a], ["f-b", b]].filter(z => !z[1]).map(z => $(z[0]).value.trim());
    if (miss.length) { $("fhelp").textContent = miss.every(Boolean) ? `I can't find ${miss.join(" or ")}. Only fighters with a UFC fight in the last three years are here.` : "Type two fighters' names."; return; }
    if (a === b) { $("fhelp").textContent = "Pick two different fighters."; return; }
    V.a = a; V.b = b;
    drawCompare();
  }

  function drawProof() {
    const t = D.test, d = S.mode === "detailed", r = t.tiers.find(z => z.over === 0.7);
    const rw = (title, p, text) => el("div", { class: "rw" }, el("h3", {}, title), el("div", { class: "rwbar", role: "img", "aria-label": `Right ${pct(p)}, wrong ${pct(1 - p)}` }, el("span", { css: { flex: `${p} 1 0` } }, `Right ${pct(p)}`), el("span", { css: { flex: `${1 - p} 1 0` } }, `Wrong ${100 - Math.round(p * 100)}%`)), el("p", { class: "note" }, text));
    fill($("fproof"), rw("Who wins", t.hit, `Tested on ${t.n.toLocaleString()} fights since January 2025 that it had never seen. Guessing would get 50%.`), rw("When it's 70% sure or more", r.hit, `That's ${r.n} of those fights.`),
      rw("Whether it goes to the judges", t.distance, "Much harder. Treat how a fight ends as a rough guide."),
      D.live ? el("p", { class: "lead" }, `Since going live: ${D.live.hit} of ${D.live.n} fights right.`) : null,
      d ? [el("h3", {}, "The surer it is, the more often it's right"), el("div", { class: "bars" }, t.tiers.map(z => bar(`Gave a fighter ${pct(z.over)}+ (${z.n})`, z.hit))), el("h3", { class: "up" }, "Said against happened"), table(["It said about", "It happened", "Fights"], t.calibration.map(c => [pct(c.said), pct(c.happened), c.n])),
        el("p", { class: "lead" }, `It names the right ending (knockout, submission or decision) ${pct(t.method)} of the time. Always saying the most common one gets ${pct(t.common)}. Fights with a UFC newcomer: ${pct(t.debut)} right.`),
        el("p", { class: "lead" }, "It looks at age, past results and who they came against, strikes landed and taken, knockdowns, takedowns, control, reach, time off and UFC experience. It doesn't know about injuries, weight cuts, short notice or fights outside the UFC.")] : null);
    fill($("frecent"), D.recent.slice(0, d ? 40 : 14).map(z => row({ a: z.a, b: z.b, p: z.p, now: { done: true, won: z.won ? 0 : 1, how: { ko: "knockout", sub: "submission", dec: "decision" }[z.how] || "", round: 0 } })));
    for (const n of $("frecent").querySelectorAll(".at")) n.textContent = n.textContent.replace(", round 0", "");
  }

  async function draw(v) {
    if (!(await load())) { for (const id of ["cards", "fproof", "fcmp"]) fill($(id), el("p", {}, "The fight predictions didn't load. Refresh the page to try again.")); return; }
    if (v === "match") drawList();
    if (v === "game" && V.bout) drawFight();
    if (v === "ask") { if (!V.a) { const m = bouts().map(z => z[1]).map(b => [find(b.a), find(b.b)]).find(z => z[0] && z[1]) || Object.keys(D.people); [V.a, V.b] = m; } drawCompare(); }
    if (v === "proof") drawProof();
    $("stamp").textContent = `Updated ${new Date(D.updated).toLocaleString([], { dateStyle: "medium", timeStyle: "short" })}. Learned from ${D.fights.toLocaleString()} UFC fights. Results up to ${new Date(D.data_to + "T12:00:00").toLocaleDateString([], { day: "numeric", month: "long" })}.`;
  }
  $("fform").addEventListener("submit", e => { e.preventDefault(); compare(); });
  return { draw, live, load, spot: () => ({ a: V.a, b: V.b, folds: [...V.folds] }), put: s => { if (s) Object.assign(V, { a: s.a, b: s.b, folds: new Set(s.folds) }); }, slug: () => V.bout ? slug(V.bout) : "", pick: s => { const z = D && bouts().find(x => slug(x[1]) === s); if (z) [V.event, V.bout] = z; return !!z; } };
};
