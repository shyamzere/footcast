"use strict";
/* Everything on the page is built with textContent, never innerHTML, so data can never run as code. */
const N = 11;
const pois = (k, l) => { let p = Math.exp(-l); for (let i = 1; i <= k; i++) p *= l / i; return p; };

/* Same maths as footcast/model.py: tests/test_site.py checks that the two agree. */
function matrix(lh, la, rho) {
  const M = [];
  let sum = 0;
  const floor = Math.max(-0.9 / Math.max(lh, la, 1), lh * la > 1 ? -0.9 / (lh * la) : -0.9);
  const r = Math.max(rho, floor);
  for (let i = 0; i < N; i++) {
    M.push([]);
    for (let j = 0; j < N; j++) {
      let p = pois(i, lh) * pois(j, la);
      if (i === 0 && j === 0) p *= 1 - lh * la * r;
      if (i === 0 && j === 1) p *= 1 + lh * r;
      if (i === 1 && j === 0) p *= 1 + la * r;
      if (i === 1 && j === 1) p *= 1 - r;
      M[i].push(p);
      sum += p;
    }
  }
  return M.map(row => row.map(p => p / sum));
}
function facts(M) {
  const f = { home: 0, draw: 0, away: 0, o15: 0, o25: 0, o35: 0, btts: 0, csh: 0, csa: 0, top: [0, 0], best: 0 };
  M.forEach((row, i) => row.forEach((p, j) => {
    if (i > j) f.home += p; else if (i === j) f.draw += p; else f.away += p;
    if (i + j > 1) f.o15 += p;
    if (i + j > 2) f.o25 += p;
    if (i + j > 3) f.o35 += p;
    if (i && j) f.btts += p;
    if (!j) f.csh += p;
    if (!i) f.csa += p;
    if (p > f.best) { f.best = p; f.top = [i, j]; }
  }));
  /* the likeliest score within the likeliest result, so the headline never contradicts the favourite */
  f.pick = f.home >= f.draw && f.home >= f.away ? "home" : f.away >= f.draw ? "away" : "draw";
  f.score = [0, 0]; f.scoreP = 0;
  M.forEach((row, i) => row.forEach((p, j) => {
    const k = i > j ? "home" : i === j ? "draw" : "away";
    if (k === f.pick && p > f.scoreP) { f.scoreP = p; f.score = [i, j]; }
  }));
  return f;
}
if (typeof module !== "undefined") module.exports = { matrix, facts };

if (typeof document !== "undefined") (async () => {
  const $ = id => document.getElementById(id);
  const el = (tag, props = {}, ...kids) => {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(props)) {
      if (k === "class") n.className = v;
      else if (k === "css") for (const [a, b] of Object.entries(v)) n.style.setProperty(a, b);
      else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
      else n.setAttribute(k, v);
    }
    n.append(...kids.filter(x => x != null));
    return n;
  };
  const pct = p => p > 0 && p < 0.01 ? "<1%" : p > 0.99 && p < 1 ? ">99%" : Math.round(p * 100) + "%";
  let D;
  try {
    const r = await fetch("data.json");
    if (!r.ok) throw new Error(r.status);
    D = await r.json();
  } catch (e) {
    $("match").replaceChildren(el("p", {}, "The predictions didn't load. Refresh the page to try again."));
    return;
  }
  const name = c => D.names[c] || c;
  const HASH = { "en.1": "premier-league", "es.1": "la-liga", cl: "champions-league" };
  const when = k => {
    const timed = k.includes("T");
    const d = timed ? new Date(k + ":00Z") : new Date(k + "T12:00:00");
    const o = { weekday: "short", day: "numeric", month: "short" };
    return d.toLocaleString([], timed ? { ...o, hour: "numeric", minute: "2-digit" } : o);
  };
  let comp = Object.keys(HASH).find(c => "#" + HASH[c] === location.hash) || "en.1", home, away, shown = 10;

  const upcoming = () => D.fixtures.filter(f => f.comp === comp && (f.kickoff.includes("T") ? new Date(f.kickoff + ":00Z") > Date.now() - 2 * 36e5 : true));

  function options(sel, chosen) {
    sel.replaceChildren(...D.clubs[comp].map(c => el("option", { value: c, ...(c === chosen ? { selected: "" } : {}) }, name(c))));
    sel.value = chosen;
  }
  function split(cls, f) {
    return el("div", { class: cls, role: "img", "aria-label": `Home ${pct(f.home)}, draw ${pct(f.draw)}, away ${pct(f.away)}` },
      ...[f.home, f.draw, f.away].map(p => el("span", { css: { "flex": `${p} 1 0` } }, cls === "wdl" ? pct(p) : "")));
  }
  function bar(label, p, cls = "") {
    return el("div", { class: "bar" }, el("span", {}, label), el("i", {}, el("b", { class: cls, css: { width: p * 100 + "%" } })), el("strong", {}, pct(p)));
  }

  function drawMatch() {
    const fx = D.fixtures.find(f => f.comp === comp && f.home === home && f.away === away);
    const at = c => D.clubs[comp].indexOf(c);
    const [lh, la] = fx ? [fx.lh, fx.la] : D.pairs[comp][at(home)][at(away)];
    const M = matrix(lh, la, D.rho), f = facts(M);
    $("match").replaceChildren(
      el("div", { class: "sides" },
        el("div", {}, el("p", { class: "name" }, name(home)), el("p", {}, `${lh.toFixed(1)} expected goals`)),
        el("div", {}, el("div", { class: "big" }, `${f.score[0]}\u2009\u2013\u2009${f.score[1]}`), el("small", {}, f.pick === "draw" ? "likeliest score for a draw" : `likeliest score if ${name(f.pick === "home" ? home : away)} win`)),
        el("div", {}, el("p", { class: "name" }, name(away)), el("p", {}, `${la.toFixed(1)} expected goals`))),
      split("wdl", f),
      el("div", { class: "key" }, el("span", {}, `${name(home)} win`), el("span", {}, "Draw"), el("span", {}, `${name(away)} win`)));

    const K = 6, max = f.best;
    const cell = (i, j) => {
      const p = M[i][j], s = p / max;
      return el("td", { class: (s > 0.62 ? "hot" : "") + (i === f.top[0] && j === f.top[1] ? " best" : ""), css: { "--p": Math.round(s * 100) + "%" },
        title: `${name(home)} ${i}, ${name(away)} ${j}: ${(p * 100).toFixed(1)}%` }, p < 0.005 ? "" : (p * 100).toFixed(0) + "%");
    };
    const nums = [...Array(K).keys()];
    $("grid").replaceChildren(el("table", {},
      el("caption", { class: "note" }, `${name(home)} goals down the side, ${name(away)} goals along the top`),
      el("tr", {}, el("td", { css: { background: "none" } }), ...nums.map(j => el("th", { scope: "col" }, String(j)))),
      ...nums.map(i => el("tr", {}, el("th", { scope: "row" }, String(i)), ...nums.map(j => cell(i, j))))));

    $("goals").replaceChildren(bar("2 or more goals", f.o15), bar("3 or more goals", f.o25), bar("4 or more goals", f.o35),
      bar("Both teams score", f.btts), bar(`${name(home)} score`, 1 - f.csa), bar(`${name(away)} score`, 1 - f.csh, "a"));

    const side = (c, lam) => D.scorers[c] && el("div", {}, el("h4", {}, name(c)),
      ...D.scorers[c].slice(0, 5).map(([who, s]) => el("p", {}, el("span", {}, who), el("strong", {}, pct(1 - Math.exp(-lam * s))))));
    const a = side(home, lh), b = side(away, la);
    $("scorers").replaceChildren(...(a || b ? [el("h2", {}, "Who scores"), el("p", { class: "note" }, "Chance of scoring at any point. Premier League clubs only."), el("div", { class: "scor" }, a, b)]
      : [el("p", { class: "note" }, "Goalscorer chances cover Premier League clubs only, because that's where free player data exists.")]));
  }

  function row(f, right, onclick) {
    const s = facts(matrix(f.lh, f.la, D.rho));
    return el(onclick ? "button" : "div", { class: "fx", ...(onclick ? { type: "button", onclick } : {}) },
      el("span", { class: "t" }, el("span", {}, `${name(f.home)} v ${name(f.away)}`), el("em", {}, right || `${s.score[0]}\u2013${s.score[1]}`)),
      split("mini", s),
      el("span", { class: "m" }, el("span", {}, `${pct(s.home)} / ${pct(s.draw)} / ${pct(s.away)}`), el("span", {}, when(f.kickoff || f.date))));
  }
  function drawFixtures() {
    const list = upcoming();
    $("fixnote").textContent = comp === "cl"
      ? "Home, draw and away chances, with the likeliest score for the favourite. The free data lists only matches with an English club, so use the team menus above for any others."
      : comp === "es.1" ? "Home, draw and away chances, with the likeliest score for the favourite. Dates further out can move." : "Home, draw and away chances, with the likeliest score for the favourite. Times are in your time zone.";
    $("fixtures").replaceChildren(...list.slice(0, shown).map(f => row(f, null, () => { home = f.home; away = f.away; refresh(); scrollTo({ top: 0, behavior: "smooth" }); })));
    if (!list.length) $("fixtures").replaceChildren(el("p", {}, "No upcoming matches in the data right now."));
    $("more").hidden = shown >= list.length;
  }

  function drawTable() {
    const t = D.tables[comp];
    $("tablebox").hidden = !t;
    if (!t) return;
    const tint = (p, c) => el("td", { class: p < 0.005 ? "z" : c, css: { "--p": Math.round(p * 55) + "%" } }, p === 0 ? "–" : pct(p));
    const head = [["Team"], ["Played", "o"], ["Points"], ["Goal diff.", "o"], ["Final points"], ["Title"], ["Top four"], ["Relegated"]];
    $("table").replaceChildren(el("thead", {}, el("tr", {}, ...head.map(([h, c]) => el("th", { scope: "col", class: c || "" }, h)))),
      el("tbody", {}, ...t.map(r => el("tr", {}, el("td", {}, name(r.team)), el("td", { class: "o" }, String(r.played)), el("td", {}, String(r.pts)),
        el("td", { class: "o" }, (r.gd > 0 ? "+" : "") + r.gd), el("td", {}, String(Math.round(r.proj))), tint(r.title, "s"), tint(r.top, "s"), tint(r.down, "d")))));
  }

  function drawProof() {
    const e = D.evaluation, c = e.confident.find(x => x.over === 0.7);
    $("verdict").textContent = `Tested on ${e.footcast.n.toLocaleString()} matches since August ${e.seasons[0]}, each predicted using only what was known beforehand. `
      + `It picked the right result ${pct(e.footcast.hit)} of the time, and ${pct(c.hit)} when it was at least 70% sure (${c.n} matches). `
      + `The likeliest score overall was exactly right ${pct(e.score_top1)} of the time.`;
    const rows = [["Footcast", e.footcast, "us"], ["Goals model alone", e.plain], ["Elo ratings", e.elo], ["Same guess every match", e.base]];
    if (e.bookmakers) rows.push([`Footcast (same ${e.bookmakers.n} matches)`, e.bookmakers.footcast, "us"], [`Bookmakers (${e.bookmakers.n} matches)`, e.bookmakers.bookmakers]);
    $("versus").replaceChildren(el("table", {}, el("tr", {}, el("th", {}, "Method"), el("th", {}, "Right result"), el("th", {}, "Error score")),
      ...rows.map(([n, s, k]) => el("tr", { class: k || "" }, el("td", {}, n), el("td", {}, (s.hit * 100).toFixed(1) + "%"), el("td", {}, s.logloss.toFixed(3))))));
    const sure = e.gain_ci[0] > 0;
    $("market").textContent = "Error score is log loss: lower is better, and it punishes being confidently wrong. "
      + (sure ? "The lead over the goals model alone is statistically solid. " : "The lead over the goals model alone is small enough that it could be luck. ")
      + (e.bookmakers ? "" : "It hasn't been compared with bookmaker odds yet, which are the toughest benchmark.");
    if (D.live) $("verdict").textContent += ` Since going live it has called ${D.live.hit} of ${D.live.n} results right.`;
    $("recent").replaceChildren(...D.recent.slice(0, 8).map(r => row(r, `${r.score[0]}\u2013${r.score[1]}`)));
    $("stamp").textContent = `Updated ${new Date(D.updated).toLocaleString([], { dateStyle: "medium", timeStyle: "short" })}. Trained on ${D.matches.toLocaleString()} matches. `
      + `Results up to: ${Object.entries(D.data_to).map(([k, v]) => `${D.comps[k]} ${when(v)}`).join(", ")}.`;
  }
  function drawCalib() {
    const box = $("calib"), W = box.clientWidth, H = 300, L = 44, B = 44, T = 10, R = 12, NS = "http://www.w3.org/2000/svg";
    if (!W) return;
    const s = (t, a, txt) => { const n = document.createElementNS(NS, t); for (const k in a) n.setAttribute(k, a[k]); if (txt) n.textContent = txt; return n; };
    const x = p => L + p * (W - L - R), y = p => H - B - p * (H - B - T);
    const g = s("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Chart: predicted chance against how often it happened. The dots sit close to the diagonal." });
    for (const p of [0, 0.25, 0.5, 0.75, 1]) g.append(s("line", { class: "ax", x1: x(0), x2: x(1), y1: y(p), y2: y(p) }),
      s("text", { x: L - 8, y: y(p) + 5, "text-anchor": "end" }, p * 100 + "%"), s("text", { x: x(p), y: H - B + 20, "text-anchor": p === 1 ? "end" : "middle" }, p * 100 + "%"));
    g.append(s("line", { class: "ideal", x1: x(0), y1: y(0), x2: x(1), y2: y(1) }), s("text", { x: (L + W - R) / 2, y: H - 4, "text-anchor": "middle" }, "What it said (up the side: what happened)"),
      s("text", { x: x(0.3), y: y(0.58), "text-anchor": "middle" }, "Dashed line = perfect"));
    for (const c of D.evaluation.calibration) {
      const dot = s("circle", { cx: x(c.said), cy: y(c.happened), r: 7 });
      dot.append(s("title", {}, `Said ${pct(c.said)}, happened ${pct(c.happened)} (${c.n} predictions)`));
      g.append(dot);
    }
    box.replaceChildren(g);
  }

  function refresh() { options($("home"), home); options($("away"), away); drawMatch(); }
  function setComp(c) {
    comp = c; shown = 10;
    const f = upcoming()[0];
    [home, away] = f ? [f.home, f.away] : D.clubs[c];
    $("tabs").replaceChildren(...Object.entries(D.comps).map(([k, n]) => el("button", { type: "button", id: "tab-" + HASH[k], "aria-pressed": String(k === comp), onclick: () => { history.replaceState(null, "", "#" + HASH[k]); setComp(k); } }, n)));
    refresh(); drawFixtures(); drawTable();
  }
  $("pick").addEventListener("submit", e => e.preventDefault());
  $("home").addEventListener("change", e => { if (e.target.value === away) away = home; home = e.target.value; refresh(); });
  $("away").addEventListener("change", e => { if (e.target.value === home) home = away; away = e.target.value; refresh(); });
  $("swap").addEventListener("click", () => { [home, away] = [away, home]; refresh(); });
  $("more").addEventListener("click", () => { shown += 20; drawFixtures(); });
  addEventListener("hashchange", () => { const c = Object.keys(HASH).find(k => "#" + HASH[k] === location.hash); if (c && c !== comp) setComp(c); });
  setComp(comp);
  drawProof();
  const ro = new ResizeObserver(drawCalib);
  ro.observe($("calib"));
})();
