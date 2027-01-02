"use strict";
/* Everything on the page is built with textContent, never as HTML, so data can never run as code. */
(async () => {
  const $ = id => document.getElementById(id);
  const el = (tag, props = {}, ...kids) => {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(props)) {
      if (v == null) continue;
      if (k === "class") n.className = v;
      else if (k === "css") for (const [a, b] of Object.entries(v)) n.style.setProperty(a, b);
      else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
      else n.setAttribute(k, v);
    }
    n.append(...kids.flat().filter(x => x != null && x !== false));
    return n;
  };
  const fill = (box, ...kids) => box.replaceChildren(...kids.flat().filter(x => x != null && x !== false));
  const pct = p => p > 0 && p < 0.01 ? "<1%" : p > 0.99 && p < 1 ? ">99%" : Math.round(p * 100) + "%";
  const ord = n => n + (n % 100 > 10 && n % 100 < 14 ? "th" : ["th", "st", "nd", "rd"][n % 10] || "th");
  const best = (n, w) => n === 1 ? w : `${ord(n)}-${w}`;
  const words = p => p >= 0.9 ? "Almost certain" : p >= 0.75 ? "Very likely" : p >= 0.6 ? "Likely" : p >= 0.45 ? "About even" : p >= 0.25 ? "Possible, but less likely than not" : p >= 0.1 ? "Unlikely" : "Very unlikely";
  const store = { get: k => { try { return localStorage.getItem(k); } catch { return null; } }, set: (k, v) => { try { localStorage.setItem(k, v); } catch { /* private window */ } } };
  const fold = s => s.normalize("NFKD").replace(/[\u0300-\u036f]/g, "").replace(/ø/gi, "o").replace(/ß/g, "ss").toLowerCase().replace(/[.'’]/g, " ").replace(/\s+/g, " ").trim();

  const root = document.documentElement, night = matchMedia("(prefers-color-scheme: dark)");
  const paint = () => {
    const dark = root.dataset.theme ? root.dataset.theme === "dark" : night.matches;
    $("theme").className = dark ? "dark" : "";
    $("theme").setAttribute("aria-label", dark ? "Switch to light mode" : "Switch to dark mode");
    document.querySelector("meta[name=theme-color]").content = getComputedStyle(document.querySelector(".top")).backgroundColor;
    return dark;
  };
  $("theme").addEventListener("click", () => { root.dataset.theme = paint() ? "light" : "dark"; store.set("footcast-theme", root.dataset.theme); paint(); });
  night.addEventListener("change", paint);
  paint();

  let D;
  try {
    const r = await fetch("data.json");
    if (!r.ok) throw new Error(r.status);
    D = await r.json();
  } catch {
    $("match").replaceChildren(el("p", {}, "The predictions didn't load. Refresh the page to try again."));
    return;
  }
  const name = c => D.names[c] || c;
  const HASH = { "en.1": "premier-league", "es.1": "la-liga", cl: "champions-league", ufc: "ufc" };
  const FIGHT = { match: "Fights", ask: "Compare", proof: "Accuracy" };
  const VIEWS = { match: "Matches", ask: "Ask", table: "Table", proof: "Accuracy" };
  const at = (comp, c) => D.clubs[comp].indexOf(c);
  const since = f => (Date.now() - new Date(f.kickoff + ":00Z")) / 6e4; // minutes from kick-off
  const live = f => !f.kickoff.includes("T") || since(f) < (f.now ? 240 : 120);
  const upcoming = c => D.fixtures.filter(f => (!c || f.comp === c) && live(f));
  const fixture = (c, h, a) => D.fixtures.find(f => f.comp === c && f.home === h && f.away === a);
  const base = (c, h, a) => { const f = fixture(c, h, a); return f ? f.p : D.pairs[c][at(c, h)][at(c, a)]; };
  /* Team news: the share of each side's usual line-up that is out tilts the win chance. Same as footcast/lineups.py. */
  const gone = t => { const l = D.news.clubs[t] || [], all = l.reduce((x, p) => x + p[1], 0) || 1; return l.reduce((x, p) => x + (S.out.has(`${t}|${p[0]}`) ? p[1] : 0), 0) / all; };
  const lost = t => S.sheet.has(t) ? gone(t) - D.news.typical : gone(t) * (1 - D.news.usual);
  const chances = (c, h, a) => {
    const x = base(c, h, a);
    if (c !== "en.1" || !(S.out.size + S.sheet.size)) return x;
    const w = D.news.weight * (lost(a) - lost(h)), ph = x[2] * Math.exp(w), pa = (1 - x[2] - x[3]) * Math.exp(-w), n = ph + x[3] + pa;
    return [x[0], x[1], ph / n, x[3] / n];
  };
  const isOut = (t, p) => S.out.has(`${t}|${p[0]}`) || ((fixture(S.comp, S.home, S.away) || {}).out || {})[t]?.includes(p[0]);
  /* Live scores. While a match is on, the page asks ESPN's public feed for the score, and nothing else ever leaves this site.
     Only numbers are read from it. If it stops answering, the page goes back to the prediction from before kick-off. */
  const FEED = D.feed, whole = z => /^\d{1,2}$/.test(String(z)) ? +z : NaN;
  function reading(e) {
    const g = e.competitions[0], t = (e.status || g.status), k = t.type, by = s => g.competitors.find(c => c.homeAway === s), h = by("home"), a = by("away");
    const score = [whole(h.score), whole(a.score)], clock = /^(\d{1,3})'?(?:\+(\d{1,2}))?/.exec(t.displayClock || "") || [], done = k.state === "post" && k.completed === true;
    if (!(done || k.state === "in") || score.some(Number.isNaN)) return null;
    const reds = [h, a].map(c => (g.details || []).filter(d => d.redCard === true && d.team && d.team.id === c.team.id).length);
    return { home: FEED.clubs[c0(h)], away: FEED.clubs[c0(a)], now: { score, reds, done, half: k.name === "STATUS_HALFTIME", extra: +t.period > 2, minute: +(clock[1] || 0), added: +(clock[2] || 0) } };
  }
  /* Confirmed line-ups, Premier League only: read from the same feed from 100 minutes before kick-off. Names are matched to each
     club's usual players, and the share of them who aren't starting tilts the chances. Fewer than 7 known names means no change. */
  async function getSheets() {
    const due = FEED ? D.fixtures.filter(f => f.comp === "en.1" && f.kickoff.includes("T") && !f.eleven && since(f) > -100 && since(f) < 130) : [];
    let changed = false;
    for (const day of new Set(due.map(f => f.kickoff.slice(0, 10).replace(/-/g, "")))) {
      const board = await fetchFeed(`${FEED.leagues["en.1"]}/scoreboard?dates=${day}`);
      for (const e of (board && board.events) || []) {
        try {
          const by = s => FEED.clubs[c0(e.competitions[0].competitors.find(c => c.homeAway === s))], f = due.find(m => m.home === by("home") && m.away === by("away"));
          if (!f || !/^\d+$/.test(e.id)) continue;
          const sheet = Maths.elevens(await fetchFeed(`${FEED.leagues["en.1"]}/summary?event=${e.id}`));
          const got = sheet && ["home", "away"].map(s => Maths.missing(D.news.clubs[f[s]] || [], sheet[s]));
          if (!got || Math.min(got[0].known, got[1].known) < 7) continue;
          const x = f.p, w = D.news.weight * (got[1].share - got[0].share), ph = x[2] * Math.exp(w), pa = (1 - x[2] - x[3]) * Math.exp(-w), n = ph + x[3] + pa;
          Object.assign(f, { before: x, p: [x[0], x[1], ph / n, x[3] / n], out: { [f.home]: got[0].out, [f.away]: got[1].out }, eleven: sheet });
          changed = true;
        } catch { /* not a shape we know */ }
      }
    }
    return changed;
  }
  async function fetchFeed(q) {
    try {
      const r = await fetch("https://site.api.espn.com/apis/site/v2/sports/soccer/" + q, { credentials: "omit", referrerPolicy: "no-referrer", cache: "no-store" });
      return r.ok ? await r.json() : null;
    } catch { return null; }
  }
  const c0 = c => String(c.team.id);
  async function getScores() {
    const on = D.fixtures.filter(f => f.kickoff.includes("T") && since(f) > -1 && since(f) < 240 && !(f.now && f.now.done));
    const asks = [...new Set(FEED ? on.map(f => `${FEED.leagues[f.comp]}/scoreboard?dates=${f.kickoff.slice(0, 10).replace(/-/g, "")}`) : [])];
    let changed = false;
    await Promise.all(asks.map(async q => {
      const board = await fetchFeed(q), events = (board && board.events) || [];
      for (const e of events) {
        let z = null;
        try { z = reading(e); } catch { /* not a shape we know */ }
        const f = z && on.find(m => q.startsWith(FEED.leagues[m.comp] + "/") && m.home === z.home && m.away === z.away);
        if (!f) continue;
        f.seen = Date.now();
        if (JSON.stringify(z.now) !== JSON.stringify(f.now)) { f.now = z.now; changed = true; }
      }
    }));
    for (const f of on) if (f.now && !f.now.done && Date.now() - f.seen > 3e5) { delete f.now; changed = true; }
    return changed;
  }
  const playing = f => !!(f && f.now && !f.now.done && !f.now.extra);
  const clock = n => n.extra ? "Extra time" : n.half ? "Half-time" : `Live, ${n.minute}${n.added ? "+" + n.added : ""} min`;
  const when = k => {
    const timed = k.includes("T"), d = timed ? new Date(k + ":00Z") : new Date(k + "T12:00:00"), o = { weekday: "short", day: "numeric", month: "short" };
    return d.toLocaleString([], timed ? { ...o, hour: "numeric", minute: "2-digit" } : o);
  };
  const S = { comp: "en.1", view: "match", home: "", away: "", shown: 10, out: new Set(), sheet: new Set(), mode: store.get("footcast-mode") === "detailed" ? "detailed" : "simple" };

  /* ---------- how likely is one particular thing ---------- */
  const P = D.people || { players: {}, out: {}, allow: {}, assists_per_goal: 0.75 };
  const IDX = Object.fromEntries(D.params.order.map((k, i) => [k, 6 + i]));
  function playerChance(p, stat, n, lam, opp, mins) {
    const m = mins || p[3], spare = mins ? mins[0] : D.params.spare;
    if (stat === "goals" || stat === "assists") {
      const recent = p[3].reduce((a, b) => a + b, 0) / p[3].length, share = p[stat === "goals" ? 4 : 5];
      if (!share || !recent) return 0;
      const rate = lam * share * (stat === "assists" ? P.assists_per_goal : 1) / recent;
      return Maths.mix(m, spare, x => Maths.poisTail(n, rate * x));
    }
    const [d, b, g] = D.params.player[stat];
    const mu = p[IDX[stat]] * Math.pow((P.allow[stat] || {})[opp] || 1, b) * Math.pow(lam / D.params.avg, g);
    return Maths.mix(m, spare, x => Maths.nbTail(mu * x / 90, n, d));
  }
  function teamMeans(comp, stat, h, a) {
    const t = D.team[comp] && D.team[comp][stat];
    if (!t) return null;
    const i = at(comp, h), j = at(comp, a);
    return [t.home * t.make[i] * t.let[j], t.away * t.make[j] * t.let[i]];
  }
  const COUNT = { corners: "corners", yellows: "yellow cards", sot: "shots on target", fouls: "fouls" };
  const PSTAT = { goals: ["Score", "goals"], assists: ["Get an assist", "assists"], shots: ["Shots", "shots"], sot: ["Shots on target", "shots on target"], tackles: ["Tackles", "tackles"],
    fouls: ["Fouls committed", "fouls"], fouled: ["Get fouled", "fouls won"], ints: ["Interceptions", "interceptions"], yellow: ["Get a yellow card", "yellow cards"], saves: ["Saves", "saves"] };
  const TSTAT = { win: "Win", nolose: "Not lose", winby: "Win by", goals: "Score", clean: "Concede nothing", nil: "Win without conceding", corners: "Corners", yellows: "Yellow cards", sot: "Shots on target", fouls: "Fouls" };
  const MSTAT = { goals: "Total goals", btts: "Both teams score", draw: "Finish level", corners: "Total corners", yellows: "Total yellow cards", sot: "Total shots on target", fouls: "Total fouls" };
  const RANGE = { p: { goals: [1, 4], assists: [1, 3], shots: [1, 7], sot: [1, 5], tackles: [1, 8], fouls: [1, 5], fouled: [1, 5], ints: [1, 5], saves: [1, 8] },
    t: { winby: [2, 5], goals: [1, 6], corners: [2, 12], yellows: [1, 6], sot: [1, 10], fouls: [6, 18] }, m: { goals: [1, 8], corners: [6, 16], yellows: [1, 9], sot: [4, 16], fouls: [14, 34] } };
  const A = { comp: "", home: "", away: "", who: "match", what: "goals", n: 3, not: false };
  const kind = () => A.who[0] === "p" ? "p" : A.who === "match" ? "m" : "t";
  const person = () => { const [, s, i] = A.who.split(":"); return { side: s, team: A[s], opp: A[s === "home" ? "away" : "home"], p: P.players[A[s]][+i] }; };

  function answer(n = A.n) {
    const r = work(n);
    /* "under 2", "won't score": the same sum, turned round */
    return A.not ? { ...r, p: 1 - r.p, start: r.start == null ? null : 1 - r.start, q: `This does not happen: ${r.q}` } : r;
  }
  function work(n) {
    const x = chances(A.comp, A.home, A.away), M = Maths.matrix(x, D.rho), f = Maths.facts(M), k = kind(), w = A.what;
    const h = name(A.home), a = name(A.away), why = [];
    if (k === "p") {
      const { side, team, opp, p } = person(), lam = x[side === "home" ? 0 : 1], full = playerChance(p, w, n, lam, opp), start = playerChance(p, w, n, lam, opp, [85]);
      const mins = p[3], avg = Math.round(mins.reduce((s, m) => s + m, 0) / mins.length), started = mins.filter(m => m >= 45).length;
      why.push(`He has averaged ${avg} minutes over ${name(team)}'s last ${mins.length} league games, and played at least half the match in ${started} of them.`);
      if (w === "goals") why.push(`${name(team)} are expected to score ${lam.toFixed(1)} here, and about ${pct(p[4])} of their goals should come from him.`);
      else if (w === "assists") why.push(`${name(team)} are expected to score ${lam.toFixed(1)} here, and he should set up about ${pct(p[5])} of the assisted ones.`);
      else {
        why.push(`He averages ${p[IDX[w]].toFixed(1)} ${PSTAT[w][1]} per full match, counting recent games more.`);
        const o = (P.allow[w] || {})[opp];
        if (o && Math.abs(o - 1) > 0.05) why.push(`${name(opp)}'s opponents get ${Math.round(Math.abs(o - 1) * 100)}% ${o > 1 ? "more" : "fewer"} ${PSTAT[w][1]} than average.`);
        if (!o) why.push(`There's no player data for ${name(opp)}'s opponents, so they count as average.`);
      }
      const news = (P.out[team] || []).find(z => z[0] === p[0]);
      if (news) why.push(`Fitness: ${news[1]}.`);
      return { p: full * p[2], start, why, q: w === "goals" && n === 1 ? `${p[0]} (${name(team)}) scores against ${name(opp)}` : w === "assists" && n === 1 ? `${p[0]} (${name(team)}) gets an assist against ${name(opp)}` : w === "yellow" ? `${p[0]} (${name(team)}) gets a yellow card against ${name(opp)}` : `${p[0]} (${name(team)}) gets ${n}+ ${PSTAT[w][1]} against ${name(opp)}` };
    }
    const goals = `The model expects ${h} ${x[0].toFixed(1)}, ${a} ${x[1].toFixed(1)} on average.`;
    if (k === "m") {
      if (w === "goals") return { p: Maths.sum(M, (i, j) => i + j >= n), why: [goals], q: `${n}+ goals in ${h} v ${a}` };
      if (w === "btts") return { p: f.btts, why: [goals, `${h} score in ${pct(1 - f.csa)} of simulated matches, ${a} in ${pct(1 - f.csh)}.`], q: `Both ${h} and ${a} score` };
      if (w === "draw") return { p: f.draw, why: [goals, `About one match in four ends level.`], q: `${h} v ${a} finishes level` };
      const mu = teamMeans(A.comp, w, A.home, A.away);
      return { p: Maths.nbTail(mu[0] + mu[1], n, D.params.team[w][1]), why: [`Expect about ${(mu[0] + mu[1]).toFixed(1)}: ${h} ${mu[0].toFixed(1)}, ${a} ${mu[1].toFixed(1)}.`, "That comes from what each side usually gets and what the other usually allows."], q: `${n}+ ${COUNT[w]} in ${h} v ${a}` };
    }
    const home = A.who === "home", us = home ? h : a, them = home ? a : h, g = fn => Maths.sum(M, (i, j) => home ? fn(i, j) : fn(j, i));
    const T = { win: [() => g((u, t) => u > t), `${us} beat ${them}`], nolose: [() => g((u, t) => u >= t), `${us} avoid defeat against ${them}`], winby: [() => g((u, t) => u - t >= n), `${us} beat ${them} by ${n} or more`],
      goals: [() => g(u => u >= n), n === 1 ? `${us} score against ${them}` : `${us} score ${n}+ against ${them}`], clean: [() => g((u, t) => t === 0), `${us} concede nothing against ${them}`], nil: [() => g((u, t) => u > t && t === 0), `${us} beat ${them} without conceding`] };
    if (T[w]) return { p: T[w][0](), why: [goals, ...reasons(A.comp, A.home, A.away).slice(0, 2).map(r => r.text)], q: T[w][1] };
    const mu = teamMeans(A.comp, w, A.home, A.away)[home ? 0 : 1];
    return { p: Maths.nbTail(mu, n, D.params.team[w][0]), why: [`Expect about ${mu.toFixed(1)} ${COUNT[w]} for ${us}, from what they usually get and what ${them} usually allow.`], q: `${us} get ${n}+ ${COUNT[w]} against ${them}` };
  }

  /* ---------- reasons in plain words ---------- */
  function reasons(comp, home, away) {
    const F = D.facts[comp], [h, a] = [F[home], F[away]], n = D.clubs[comp].length, where = comp === "cl" ? `the ${n} clubs here` : "the league", out = [];
    const add = (size, who, text) => out.push({ size, who, text });
    const duel = (att, def, x, y, who) => {
      const good = n / 2 - att, weak = def - n / 2;
      if (att <= n * 0.3 && def >= n * 0.55) add(good + weak, who, `${name(x)} have the ${best(att, "best attack")} in ${where}, up against ${name(y)}, whose defence ranks ${ord(def)}.`);
      else if (att <= n * 0.2) add(good, who, `${name(x)} have the ${best(att, "best attack")} in ${where}.`);
      if (def <= n * 0.2) add(n / 2 - def, who === "home" ? "away" : "home", `${name(y)} have the ${best(def, "best defence")} in ${where}.`);
      if (att >= n * 0.75) add(att - n / 2, who === "home" ? "away" : "home", `${name(x)}'s attack ranks only ${ord(att)}.`);
    };
    duel(h[0], a[1], home, away, "home");
    duel(a[0], h[1], away, home, "away");
    const gap = h[3] - a[3];
    if (Math.abs(gap) > 60) add(Math.abs(gap) / 25, gap > 0 ? "home" : "away", `${name(gap > 0 ? home : away)} have the stronger track record over the past few seasons.`);
    for (const [t, w] of [[home, "home"], [away, "away"]]) {
      const l = D.form[t].slice(-5), won = l.filter(r => r[4] > r[5]).length, lost = l.filter(r => r[4] < r[5]).length;
      if (l.length === 5 && won >= 4) add(4 + won, w, `${name(t)} are in form, with ${won} wins from their last 5.`);
      if (l.length === 5 && lost >= 3) add(3 + lost, w === "home" ? "away" : "home", `${name(t)} have lost ${lost} of their last 5.`);
      const usual = (comp === "es.1" ? [] : D.news.clubs[t]) || [], all = usual.reduce((x, p) => x + p[1], 0), miss = usual.filter(p => p[2] >= 0.5 && p[1] > all * 0.04 && !S.out.has(`${t}|${p[0]}`));
      if (miss.length) add(3, w === "home" ? "away" : "home", `${name(t)} could be without ${miss.slice(0, 2).map(z => z[0]).join(" and ")}. ${comp === "en.1" ? "The prediction updates when line-ups are out." : "That isn't counted in the win chance."}`);
    }
    const f = fixture(comp, home, away);
    if (f && f.rest && Math.abs(f.rest[0] - f.rest[1]) >= 3) add(2, f.rest[0] > f.rest[1] ? "home" : "away", `${name(f.rest[0] > f.rest[1] ? home : away)} have had more rest: ${Math.max(...f.rest)} days against ${Math.min(...f.rest)}.`);
    add(4.5, "home", `${name(home)} are at home, which usually means about 20% more goals.`);
    return out.sort((x, y) => y.size - x.size);
  }

  /* ---------- pieces ---------- */
  const split = (cls, f) => el("div", { class: cls, role: "img", "aria-label": `Home ${pct(f.home)}, draw ${pct(f.draw)}, away ${pct(f.away)}` },
    [f.home, f.draw, f.away].map(p => el("span", { css: { flex: `${p} 1 0` } }, cls === "wdl" ? pct(p) : "")));
  const bar = (label, p, cls = "") => el("div", { class: "row" }, el("span", {}, label), el("i", {}, el("b", { class: cls, css: { width: p * 100 + "%" } })), el("strong", {}, pct(p)));
  const line = (l, r) => el("li", {}, el("span", {}, l), el("strong", {}, r));
  const table = (head, rows) => el("table", { class: "data" }, el("thead", {}, el("tr", {}, head.map(h => el("th", { scope: "col" }, h)))), el("tbody", {}, rows.map(r => el("tr", { class: r.us ? "us" : null }, r.map(c => el("td", {}, String(c)))))));
  const press = (box, items, now, fn, id) => box.replaceChildren(...Object.entries(items).map(([k, n]) => el("button", { type: "button", id: id + (HASH[k] || k), "aria-pressed": String(k === now), onclick: () => fn(k) }, n)));
  /* a plain shirt in each club's main colours: body, sleeves */
  const KITS = { arsenal: "d8161f,fff", "aston villa": "7a1c3c,9fc8ea", bournemouth: "c8102e,111", brentford: "d8161f,fff", "brighton hove albion": "0a57b8,fff", chelsea: "1a49a8,1a49a8", "coventry city": "6cb5e8,fff", "crystal palace": "1b458f,c4122e",
    everton: "1c4fa3,fff", fulham: "fff,111", "hull city": "f5971d,111", "ipswich town": "2a55a5,fff", "leeds united": "fff,1d428a", liverpool: "c8102e,c8102e", "manchester city": "7ab8e6,7ab8e6", "manchester united": "d81e2c,d81e2c", "newcastle united": "111,fff",
    "nottingham forest": "d3111b,fff", sunderland: "e1141e,fff", "tottenham hotspur": "fff,132257", "deportivo alaves": "1a55a5,fff", athletic: "d8161f,fff", "atletico madrid": "c8202f,fff", barcelona: "1f3f8f,a4123f", "celta vigo": "8cc3ea,fff",
    "deportivo la coruna": "2a64b8,fff", elche: "fff,0a7a3d", "espanyol barcelona": "1a72c0,fff", getafe: "1c4fa3,1c4fa3", levante: "1b4a9c,a3123c", malaga: "4aa3dc,fff", osasuna: "c8202f,14264f", "real racing santander": "fff,0a7a3d", "rayo vallecano madrid": "fff,d8161f",
    "real betis balompie": "0a8f4c,fff", "real madrid": "fff,e9e4f2", "real sociedad futbol": "1f5cb0,fff", sevilla: "fff,c8202f", valencia: "fff,111", villarreal: "f7dc1b,f7dc1b", "aek athen": "f2c500,111", atalanta: "1b5fae,111", "bayer leverkusen": "d8161f,111",
    "bayern munchen": "d3112c,d3112c", "brugge kv": "1a6fc0,111", como: "2a55a5,2a55a5", "borussia dortmund": "f7dc1b,111", "eintracht frankfurt": "111,d8161f", fenerbahce: "f2d21b,14264f", galatasaray: "f0a51e,a3172f", "internazionale milano": "1b58b0,111",
    juventus: "fff,111", lask: "111,fff", lens: "f2c500,d8161f", lille: "d3112c,14264f", "olympique marseille": "fff,2f9fd6", monaco: "d8161f,fff", napoli: "2a9ae0,fff", "paris saint germain": "14264f,d3112c", porto: "1a55a5,fff", "rb leipzig": "fff,d3112c",
    roma: "8e1f2f,f0a51e", "slavia praha": "d8161f,fff", "sporting clube portugal": "0a7a4c,fff", viking: "14306b,fff" };
  const kit = c => {
    const NS = "http://www.w3.org/2000/svg", g = document.createElementNS(NS, "svg"), [body, arm] = (KITS[c] || "8a9790,8a9790").split(",").map(x => "#" + x);
    g.setAttribute("viewBox", "0 0 32 32"); g.setAttribute("class", "kit"); g.setAttribute("aria-hidden", "true");
    for (const [d, f] of [["M10 4 2 10l4 6 4-2.500zM22 4l8 6-4 6-4-2.500z", arm], ["M10 4q6 5 12 0v25H10z", body]]) {
      const q = document.createElementNS(NS, "path");
      q.setAttribute("d", d); q.setAttribute("fill", f); q.setAttribute("stroke", "#7d8a83"); q.setAttribute("stroke-width", "1"); q.setAttribute("stroke-linejoin", "round");
      g.append(q);
    }
    return g;
  };
  const shot = f => `${f.score[0]}\u2009\u2013\u2009${f.score[1]}`;
  const sayLive = (f, h, a) => f.draw >= Math.max(f.home, f.away) ? "Heading for a draw" : sayWin(f, h, a);
  const sayWin = (f, h, a) => Math.max(f.home, f.away) < 0.45 ? "Too close to call" : `${name(f.home >= f.away ? h : a)} to win`;

  /* ---------- one match ---------- */
  const sure = p => p >= 0.75 ? "Very likely" : p >= 0.6 ? "Likely" : p >= 0.45 ? "Favourites, but it could go either way" : "Slight edge only";
  function drawMatch() {
    if (!S.home) return;
    const { comp, home, away } = S, x = chances(comp, home, away), fx = fixture(comp, home, away), now = fx && fx.now, on = playing(fx), pre = Maths.facts(Maths.matrix(x, D.rho)), M = on ? Maths.live(x, D.rho, now, FEED.sums) : Maths.matrix(x, D.rho), f = on ? Maths.facts(M) : pre, H = name(home), W = name(away), d = S.mode === "detailed";
    const top = Math.max(f.home, f.away), q = fx && fx.market, lead = pre.home >= pre.away ? home : away, other = lead === home ? away : home;
    const news = comp === "en.1" && (S.sheet.size || gone(home) + gone(away) > 0), official = fx && fx.eleven;
    $("hero").setAttribute("aria-live", now ? "off" : "polite");
    const chance = z => `${H} ${pct(z[0])}, draw ${pct(z[1])}, ${W} ${pct(z[2])}`, ahead = f.home >= f.away ? home : away, reds = now ? [[H, now.reds[0]], [W, now.reds[1]]].filter(r => r[1]).map(r => `${r[0]} are down to ${11 - r[1]} players`) : [];
    const right = now && now.done && (now.score[0] > now.score[1] ? pre.home : now.score[0] === now.score[1] ? pre.draw : pre.away) === Math.max(pre.home, pre.draw, pre.away);
    if (now) fill($("hero"), el("div", {}, el("span", { class: now.done ? null : "onair" }, now.done ? "Full time" : clock(now))),
      el("div", { class: "vs" }, el("div", {}, kit(home), el("h3", {}, H)), el("div", {}, el("div", { class: "big" }, shot(now)), el("small", {}, now.done ? "final score" : "score now")), el("div", {}, kit(away), el("h3", {}, W))),
      on ? [el("div", { class: "big say" }, sayLive(f, home, away)), el("p", { class: "conf" }, f.draw >= top ? `${pct(f.draw)} chance it ends level` : `${name(ahead)} have a ${pct(top)} chance right now`),
        split("wdl", f), el("div", { class: "key" }, el("span", {}, H), el("span", {}, "Draw"), el("span", {}, W)), reds.length ? el("p", { class: "conf bk" }, reds.join(". ")) : null]
        : now.done ? el("div", { class: "big say" }, right ? "We called it" : "We got this one wrong") : el("p", { class: "conf" }, "Our chances cover the 90 minutes only."),
      el("p", { class: "conf bk" }, `Before kick-off we said: ${chance([pre.home, pre.draw, pre.away])}`), q ? el("p", { class: "conf bk" }, `Bookmakers reckoned: ${chance(q)}`) : null);
    else fill($("hero"), el("div", {}, (fx ? when(fx.kickoff) : "A what-if match") + (official ? ". Line-ups are in" : news ? ", with your line-ups" : "")),
      el("div", { class: "vs" }, el("div", {}, kit(home), el("h3", {}, H), d && el("small", {}, `${x[0].toFixed(2)} expected goals`)),
        el("div", {}, el("div", { class: "big" }, shot(f)), el("small", {}, `most likely score, ${pct(f.scoreP)}`)), el("div", {}, kit(away), el("h3", {}, W), d && el("small", {}, `${x[1].toFixed(2)} expected goals`))),
      el("div", { class: "big say" }, sayWin(f, home, away)), el("p", { class: "conf" }, top < 0.45 ? `${name(lead)} have a slight edge` : `${pct(top)} chance. ${sure(top)}`),
      split("wdl", f), el("div", { class: "key" }, el("span", {}, H), el("span", {}, "Draw"), el("span", {}, W)),
      q ? el("p", { class: "conf bk" }, `Bookmakers reckoned: ${chance(q)}`) : null);

    const all = [[home, x[0], away], [away, x[1], home]].flatMap(([t, l, o]) => (P.players[t] || []).filter(p => !isOut(t, p)).map(p => [p[0], playerChance(p, "goals", 1, l, o) * p[2]])).sort((a, b) => b[1] - a[1]);
    const why = reasons(comp, home, away), side = lead === home ? "home" : "away", pros = why.filter(r => r.who === side).slice(0, d ? 6 : 3), cons = why.filter(r => r.who !== side).slice(0, d ? 6 : 2);
    fill($("why"), el("h2", {}, now ? `Why we picked ${name(lead)}` : `Why ${name(lead)}`), pros.length ? el("ul", { class: "why" }, pros.map(r => el("li", {}, r.text))) : el("p", { class: "note" }, "There's very little between these two."),
      cons.length ? [el("h3", {}, `What could go wrong`), el("ul", { class: "why" }, cons.map(r => el("li", {}, r.text)))] : null);
    const met = D.results[comp].filter(r => (r[1] === at(comp, home) && r[2] === at(comp, away)) || (r[2] === at(comp, home) && r[1] === at(comp, away))).pop();
    fill($("keys"), line(on ? "Likeliest final scores" : "Likeliest scores", f.three.map(([p, i, j]) => `${i}\u2013${j} ${pct(p)}`).join(", ")), line(`${name(f.safe === "home" ? home : away)} win or draw`, pct(f.safeP)), line("3 or more goals", pct(f.o25)), line("Both teams score", pct(f.btts)),
      all.length && !now ? line("Most likely scorer", `${all[0][0]}, ${pct(all[0][1])}`) : null,
      met ? line("Last time they met", `${name(D.clubs[comp][met[1]])} ${met[3]}\u2013${met[4]} ${name(D.clubs[comp][met[2]])}`) : null);
    drawNews();
    if (d) { drawMarket(fx, pre); detail(comp, home, away, x, M, f, fx); }
  }
  function drawMarket(fx, f) {
    const box = $("marketview"), { comp, home, away } = S;
    if (!fx || !fx.market) {
      fill(box, el("p", { class: "note" }, comp === "cl" ? "Free odds cover the Premier League and La Liga only." : "No odds for this match yet. They usually appear a few days before kick-off."));
      return;
    }
    const m = fx.market, up = m[0] >= m[2], fav = up ? home : away, dog = up ? away : home, pf = Math.max(m[0], m[2]), pd = Math.min(m[0], m[2]), ours = [f.home, f.draw, f.away];
    const gap = Math.abs(m[0] - ours[0]) > Math.abs(m[2] - ours[2]) ? [home, m[0] - ours[0]] : [away, m[2] - ours[2]], close = pf - pd < 0.06, two = (n, p) => el("div", {}, el("p", {}, el("small", {}, n)), el("p", { class: "t" }, p));
    const bars = q => el("div", { class: "mini", role: "img", "aria-label": `Home ${pct(q[0])}, draw ${pct(q[1])}, away ${pct(q[2])}` }, q.map(p => el("span", { css: { flex: `${p} 1 0` } }, pct(p))));
    fill(box, el("div", { class: "mk" }, two(close ? "Slight favourites" : "Favourites", `${name(fav)}, ${pct(pf)}`), two("Underdogs", `${name(dog)}, ${pct(pd)}`)),
      el("div", { class: "pair" }, el("span", {}, "Betting market"), bars(m), el("span", {}, "Footcast"), bars(ours)),
      el("p", { class: "note gap2" }, Math.abs(gap[1]) >= 0.1 ? `They disagree about ${name(gap[0])}: the market gives them ${pct(Math.abs(gap[1]))} ${gap[1] > 0 ? "more" : "less"}. That's usually team news one side knows and the other doesn't, so check who's playing.` : "They broadly agree."),
      fx.moved >= 0.06 ? el("p", { class: "note" }, `The odds have moved by ${pct(fx.moved)} since they were first seen. Big moves are nearly always injuries or line-ups. Very rarely they are something worse, so treat this match with extra care.`) : null,
      el("p", { class: "note" }, `Odds from ${fx.source}, turned into chances with the bookmaker's cut taken out. They're here to compare with and never change Footcast's prediction.`));
  }
  function drawNews() {
    const { comp, home, away } = S, on = comp === "en.1";
    const fx = fixture(comp, home, away), sheet = fx && fx.eleven;
    $("newsbox").hidden = !on || !!sheet || !!(fx && fx.now);
    $("sheets").hidden = !sheet;
    if (sheet) {
      const was = fx.before;
      fill($("sheets"), el("h2", {}, "Line-ups are in"), el("p", {}, `They moved the prediction: ${name(home)} ${pct(was[2])} \u2192 ${pct(fx.p[2])}, ${name(away)} ${pct(1 - was[2] - was[3])} \u2192 ${pct(1 - fx.p[2] - fx.p[3])}.`),
        el("div", { class: "cols" }, [["home", home], ["away", away]].map(([k, t]) => el("div", {}, el("h3", {}, name(t)), el("p", {}, sheet[k].join(", ")),
          fx.out[t].length ? el("p", { class: "note" }, `Usual players not starting: ${fx.out[t].slice(0, 5).join(", ")}`) : null))));
      return;
    }
    if (!on) return;
    const flip = k => { S.out.has(k) ? S.out.delete(k) : S.out.add(k); drawMatch(); };
    $("newslist").replaceChildren(...[home, away].map(t => el("div", {}, el("h3", {}, name(t)), el("div", { class: "chips" }, (D.news.clubs[t] || []).slice(0, S.mode === "detailed" ? 18 : 12).map((p, i) => {
      const k = `${t}|${p[0]}`, id = `out-${t === home ? "h" : "a"}-${i}`;
      return el("button", { type: "button", id, "aria-pressed": String(S.out.has(k)), onclick: () => { flip(k); $(id).focus(); } }, p[0], p[2] > 0 ? el("small", {}, p[2] >= 1 ? " injured" : " doubtful") : null);
    })))));
    const b = base(comp, home, away), x = chances(comp, home, away), hit = [home, away].some(t => gone(t) > 0 || S.sheet.has(t));
    $("newsay").textContent = hit ? `${name(home)} ${pct(b[2])} \u2192 ${pct(x[2])}, ${name(away)} ${pct(1 - b[2] - b[3])} \u2192 ${pct(1 - x[2] - x[3])}` : "";
  }
  /* Read a pasted team sheet: any regular whose surname isn't in it is marked as not starting. */
  function readSheet(text) {
    const q = " " + fold(text).replace(/[^a-z\- ]/g, " ").replace(/-/g, " ").replace(/\s+/g, " ") + " ", said = [];
    S.out.clear(); S.sheet.clear();
    for (const t of [S.home, S.away]) {
      const full = Object.fromEntries((P.players[t] || []).map(p => [p[0], fold(p[p.length - 1])]));
      const inIt = p => { const short = fold(p[0]).replace(/-/g, " ").split(" ").filter(w => w.length > 2), f = (full[p[0]] || "").replace(/-/g, " ").split(" ").slice(1).filter(w => w.length > 4); return (short.length && short.every(w => q.includes(` ${w} `))) || (short.length ? q.includes(` ${short[short.length - 1]} `) : false) || (!short.length && f.some(w => q.includes(` ${w} `))); };
      const l = D.news.clubs[t] || [], found = l.filter(inIt).length;
      if (found >= 7) { S.sheet.add(t); l.filter(p => !inIt(p)).forEach(p => S.out.add(`${t}|${p[0]}`)); said.push(`${name(t)}: found ${found} starters.`); }
      else said.push(`${name(t)}: only found ${found} names, so nothing has changed. Check the spelling or tap players below.`);
    }
    drawMatch();
    $("sheetsay").textContent = said.join(" ");
  }
  function detail(comp, home, away, x, M, f, fx) {
    const H = name(home), W = name(away), nums = [0, 1, 2, 3, 4, 5];
    $("grid").replaceChildren(el("table", {}, el("caption", {}, `${H} down the side, ${W} along the top`),
      el("tr", {}, el("td", { class: "no" }), nums.map(j => el("th", { scope: "col" }, String(j)))),
      nums.map(i => el("tr", {}, el("th", { scope: "row" }, String(i)), nums.map(j => { const p = M[i][j], s = p / f.best;
        return el("td", { class: (s > 0.62 ? "hot" : "") + (i === f.top[0] && j === f.top[1] ? " best" : ""), css: { "--p": Math.round(s * 100) + "%" }, title: `${H} ${i}, ${W} ${j}: ${(p * 100).toFixed(1)}%` }, p < 0.005 ? "" : Math.round(p * 100) + "%"); })))));
    $("goals").replaceChildren(bar("2 or more goals", f.o15), bar("3 or more goals", f.o25), bar("4 or more goals", f.o35), bar("Both teams score", f.btts), bar(`${H} concede none`, f.csh), bar(`${W} concede none`, f.csa, "a"));
    const ex = Object.entries(COUNT).map(([k, l]) => [l, teamMeans(comp, k, home, away)]).filter(r => r[1]);
    $("extras").replaceChildren(...(ex.length ? [el("h3", {}, "Also expected"), table(["", H, W, "Total"], ex.map(([l, m]) => [l[0].toUpperCase() + l.slice(1), m[0].toFixed(1), m[1].toFixed(1), (m[0] + m[1]).toFixed(1)]))] : [el("p", { class: "note" }, "Corners, cards and fouls are covered in the Premier League and La Liga only.")]));
    const F = D.facts[comp], n = D.clubs[comp].length, q = t => D.form[t].slice(-5).map(r => r[4] > r[5] ? "W" : r[4] === r[5] ? "D" : "L").join(" ");
    const cmp = [["Attack", 0], ["Defence", 1], ["Long-term results", 2]].map(([l, i]) => [ord(F[home][i]), `${l}, rank of ${n}`, ord(F[away][i])]);
    cmp.push([F[home][3], "Elo rating", F[away][3]], [q(home), "Last five, newest on the right", q(away)]);
    if (fx && fx.rest) cmp.push([fx.rest[0] >= 14 ? "14+" : fx.rest[0], "Days of rest", fx.rest[1] >= 14 ? "14+" : fx.rest[1]]);
    $("compare").replaceChildren(el("div", { class: "scroll" }, el("table", { class: "data" }, el("thead", {}, el("tr", {}, el("th", {}, H), el("th", { class: "mid" }, ""), el("th", {}, W))), el("tbody", {}, cmp.map(([a, l, b]) => el("tr", {}, el("td", {}, String(a)), el("td", { class: "mid" }, l), el("td", { class: "us" }, String(b))))))));
    $("models").replaceChildren(el("h3", {}, "What each model says"), ...(fx ? [table(["Model", H, "Draw", W], [["Goals scored", ...fx.views[0].map(pct)], ["Chances created", ...fx.views[1].map(pct)], ["Direct result", ...fx.views[2].map(pct)], Object.assign(["Final answer", pct(x[2]), pct(x[3]), pct(1 - x[2] - x[3])], { us: true })]),
      el("p", { class: "note" }, "The final answer also uses form, rest and faster-reacting versions of the first two.")] : [el("p", { class: "note" }, "The breakdown is there for matches on the fixture list.")]));
    const out = [home, away].flatMap(t => (P.out[t] || []).slice(0, 5).map(z => [z[0], name(t), z[1]]));
    $("missing").replaceChildren(el("h3", {}, "Injured or doubtful"), out.length ? table(["Player", "Club", "News"], out) : el("p", { class: "note" }, comp === "es.1" ? "Injury news covers Premier League clubs only." : "No injury news for these clubs."));
    $("form").replaceChildren(el("h3", {}, "Recent matches"), ...[home, away].map(t => el("div", {}, table([name(t), "", ""], D.form[t].slice(-5).reverse().map(r => [`${r[3]} (${r[2] ? "home" : "away"})`, `${r[4]}\u2013${r[5]}`, when(r[0])])))));
    const i = at(comp, home), j = at(comp, away), met = D.results[comp].filter(r => (r[1] === i && r[2] === j) || (r[1] === j && r[2] === i)).slice(-6).reverse();
    $("h2h").replaceChildren(el("h3", {}, "When they last met"), met.length ? table(["Match", "Score", "Date"], met.map(r => [`${name(D.clubs[comp][r[1]])} v ${name(D.clubs[comp][r[2]])}`, `${r[3]}\u2013${r[4]}`, new Date(Date.UTC(2018, 0, 1 + r[0], 12)).toLocaleDateString([], { day: "numeric", month: "short", year: "numeric" })]))
      : el("p", { class: "note" }, "No meetings in this competition since 2022. Past meetings are shown for interest. They add nothing once team strength is known, so the model leaves them out."));
    const rows = [[home, x[0], away], [away, x[1], home]].flatMap(([t, l, o]) => (P.players[t] || []).filter(p => !isOut(t, p)).slice(0, 11).map(p => ({ t, p, v: ["goals", "assists", "shots", "tackles", "yellow"].map((s, k) => p[1] === "GK" ? null : playerChance(p, s, [1, 1, 2, 2, 1][k], l, o) * p[2]) }))).filter(r => r.v[0] != null).sort((a, b) => b.v[0] - a.v[0]);
    $("playerbox").hidden = !rows.length;
    $("playernote").textContent = (fx && fx.now ? "Worked out before kick-off. " : "") + "Chance of each happening in this match, allowing for how much each player has been playing. Premier League clubs only.";
    $("players").replaceChildren(el("thead", {}, el("tr", {}, ["Player", "Club", "Scores", "Assists", "2+ shots", "2+ tackles", "Booked"].map((h, k) => el("th", { scope: "col", class: k === 1 ? "o" : null }, h)))),
      el("tbody", {}, rows.map(r => el("tr", {}, el("td", {}, r.p[0]), el("td", { class: "o" }, name(r.t)), r.v.map(v => el("td", { class: "s", css: { "--p": Math.round(v * 60) + "%" } }, pct(v)))))));
  }

  /* ---------- the list of matches ---------- */
  function matchRow(f, onclick) {
    const now = f.now, on = playing(f), s = Maths.facts(on ? Maths.live(f.p, D.rho, now, FEED.sums) : Maths.matrix(f.p, D.rho)), level = on && s.draw >= Math.max(s.home, s.away), top = level ? s.draw : Math.max(s.home, s.away), lead = s.home >= s.away, r = f.score || (now && now.done ? now.score : null), d = S.mode === "detailed", close = top < 0.45;
    const won = r && ((r[0] > r[1] ? s.home : r[0] === r[1] ? s.draw : s.away) === Math.max(s.home, s.draw, s.away)), score = r || (now ? now.score : s.score), who = name(lead ? f.home : f.away);
    const team = (c, i, up) => el("span", { class: up ? "w" : null }, kit(c), name(c), el("i", {}, String(score[i])));
    return el(onclick ? "button" : "div", { class: "mt", ...(onclick ? { type: "button", onclick } : {}) },
      el("span", { class: "tm" }, team(f.home, 0, r ? r[0] > r[1] : lead && !close && !level), team(f.away, 1, r ? r[1] > r[0] : !lead && !close && !level)),
      r ? el("span", { class: "pk" }, el("b", { class: won ? "yes" : "no" }, won ? "Right" : "Wrong"), el("small", {}, `Picked ${who}`)) : el("span", { class: "pk" }, el("b", { class: close ? "dim" : null }, close ? "Close" : pct(top)), el("small", {}, level ? "ends level" : close ? "either could win" : `${who} win`)),
      d ? split("mini", s) : null, now ? el("span", { class: now.done ? "at" : "at on" }, now.done ? "Full time" : clock(now)) : !r && f.kickoff.includes("T") ? el("span", { class: "at" }, new Date(f.kickoff + ":00Z").toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }) + (f.eleven ? ". Line-ups in" : "")) : null, d || (r && f.date) ? el("span", { class: "when" }, f.date ? when(f.date) : `${pct(s.home)} home, ${pct(s.draw)} draw, ${pct(s.away)} away`) : null);
  }
  const open = f => { S.home = f.home; S.away = f.away; S.out.clear(); S.sheet.clear(); $("paste").value = ""; $("sheetsay").textContent = ""; go("game"); };
  function drawFixtures() {
    const list = upcoming(S.comp), days = new Map();
    for (const f of list.slice(0, S.shown)) {
      const t = f.kickoff.includes("T") ? new Date(f.kickoff + ":00Z") : new Date(f.kickoff + "T12:00:00");
      const k = t.toLocaleDateString([], { weekday: "long", day: "numeric", month: "long" });
      days.set(k, [...(days.get(k) || []), f]);
    }
    $("days").replaceChildren(...(list.length ? [...days].flatMap(([k, l]) => [el("h3", { class: "day" }, k), el("div", { class: "list" }, l.map(f => matchRow(f, () => visit(() => open(f)))))]) : [el("p", {}, "No coming matches in the data right now.")]));
    $("more").hidden = S.shown >= list.length;
  }
  function drawPick() {
    for (const s of ["home", "away"]) { $(s).replaceChildren(...D.clubs[S.comp].map(c => el("option", { value: c }, name(c)))); $(s).value = S[s]; }
  }

  /* ---------- ask page ---------- */
  function drawBuilder() {
    const opts = (box, list, now) => { box.replaceChildren(...list.map(([v, l]) => el("option", { value: v }, l))); box.value = String(now); };
    const id = f => `${f.comp}|${f.home}|${f.away}`, seen = new Set(), list = [];
    const add = f => { if (!seen.has(id(f))) { seen.add(id(f)); list.push([id(f), `${name(f.home)} v ${name(f.away)}${f.kickoff ? ", " + when(f.kickoff) : ""}`]); } };
    add({ ...A, kickoff: (fixture(A.comp, A.home, A.away) || {}).kickoff });
    upcoming(A.comp).filter(f => (new Date(f.kickoff.slice(0, 10)) - Date.now()) / 864e5 < 45).forEach(add);
    opts($("a-match"), list, id(A));
    const ppl = s => (P.players[A[s]] || []).map((p, i) => [`p:${s}:${i}`, `${p[0]} (${name(A[s])})`]).sort((a, b) => a[1].localeCompare(b[1]));
    opts($("a-who"), [["match", "The match"], ["home", name(A.home)], ["away", name(A.away)], ...ppl("home"), ...ppl("away")], A.who);
    const k = kind(), counts = !!D.team[A.comp];
    const what = k === "p" ? Object.entries(PSTAT).filter(([s]) => (person().p[1] === "GK") === (s === "saves")).map(([s, l]) => [s, l[0]]) : Object.entries(k === "m" ? MSTAT : TSTAT).filter(([s]) => counts || !COUNT[s]);
    if (!what.some(w => w[0] === A.what)) A.what = what[0][0];
    opts($("a-what"), what, A.what);
    const r = RANGE[k][A.what];
    $("a-nbox").hidden = !r;
    if (r) { A.n = Math.min(Math.max(A.n, r[0]), r[1]); opts($("a-n"), Array.from({ length: r[1] - r[0] + 1 }, (_, i) => [r[0] + i, `${r[0] + i} or more`]), A.n); } else A.n = 1;
    drawAnswer();
  }
  function drawAnswer() {
    const r = answer(), ten = Math.round(r.p * 10), d = S.mode === "detailed", range = RANGE[kind()][A.what];
    fill($("answer"), el("h3", {}, r.q), el("div", { class: "big" }, pct(r.p)), el("p", { class: "word" }, words(r.p)), (fixture(A.comp, A.home, A.away) || {}).now ? el("p", { class: "note" }, "This was worked out before kick-off. Live chances are on the match page.") : null,
      el("div", { class: "dots", role: "img", "aria-label": `About ${ten} in 10` }, Array.from({ length: 10 }, (_, i) => el("i", { class: i < ten ? "on" : "" }))),
      r.start != null && Math.abs(r.start - r.p) >= 0.02 ? el("p", {}, `If he starts, it goes to ${pct(r.start)}.`) : null, el("ul", { class: "why" }, r.why.map(t => el("li", {}, t))),
      d && range ? el("div", {}, el("h3", {}, "Every number"), el("div", { class: "bars" }, Array.from({ length: range[1] - range[0] + 1 }, (_, i) => bar(`${range[0] + i} or more`, work(range[0] + i).p)))) : null);
  }
  const NUM = { one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7, eight: 8, nine: 9, ten: 10, twice: 2, brace: 2, "hat-trick": 3, "hat trick": 3, hattrick: 3 };
  function parse(text) {
    const q = " " + fold(text.replace(/(\d+)[.,]5\b/g, (_, d) => String(+d + 1)).replace(/\b(over|more than) (\d+)(?![\d.,])/gi, (m, w, d, i, all) => /[.,]5/.test(text) ? d : `at least ${+d + 1}`)).replace(/[?!,:;()"]/g, " ").replace(/\s+/g, " ").replace(/ or not $/, "") + " ", has = (...w) => w.some(s => q.includes(s));
    /* longest names first, so "Bruno Fernandes" is not read as another Bruno */
    const teams = Object.keys(D.names).flatMap(c => [...new Set([fold(name(c)), c, ...(({ "manchester united": ["man utd", "manchester utd"], "tottenham hotspur": ["spurs"], "wolverhampton wanderers": ["wolves"], "atletico madrid": ["atleti"], "barcelona": ["barca"], "paris saint germain": ["psg"] })[c] || [])])].map(n => [n, c]))
      .filter(([n]) => q.includes(` ${n} `) || q.includes(` ${n}s `)).sort((a, b) => b[0].length - a[0].length);
    const people = Object.entries(P.players).flatMap(([t, l]) => l.map((p, i) => { const short = fold(p[0]), full = fold(p[p.length - 1]), last = short.split(" ").pop(); return { t, i, p, score: full.split(" ").filter(w => w.length > 2 && q.includes(` ${w} `)).length > 1 ? 200 + full.length :  q.includes(` ${short} `) || q.includes(` ${short} s `) ? 100 + short.length : last.length > 3 && (q.includes(` ${last} `) || q.includes(` ${last} s `)) ? last.length : full.split(" ").slice(1).some(w => w.length > 4 && q.includes(` ${w} `)) ? 1 : 0 }; }))
      .filter(z => z.score).sort((a, b) => b.score - a.score);
    const spot = z => q.indexOf(` ${z[0]}`), club = [...new Set([...teams].sort((a, b) => spot(a) - spot(b)).map(z => z[1]))], who = people.find(z => club.includes(z.t)) || people[0];
    if (!who) for (const [t, l] of Object.entries(P.out)) for (const z of l) if (z[2] === 0 && q.includes(` ${fold(z[0])} `)) return `${z[0]} isn't expected to play for ${name(t)} right now: ${z[1]}.`;
    const rest = who ? club.filter(c => c !== who.t) : club, first = who ? who.t : club[0];
    if (!first) return "I couldn't find a team or player in that. Player questions cover Premier League clubs only. Try a surname, like Haaland, or build it below.";
    const other = who ? rest[0] : club[1];
    const fits = z => (z.home === first || z.away === first) && (!other || z.home === other || z.away === other);
    let f = upcoming(S.comp).find(fits) || upcoming().find(fits);
    if (!f && other) { const c = ["en.1", "es.1", "cl"].find(k => at(k, first) >= 0 && at(k, other) >= 0); if (c) f = { comp: c, home: first, away: other }; }
    if (!f) return `I can't find a coming match for ${name(first)}${other ? " against " + name(other) : ""}.`;
    const digit = q.match(/ (\d+)\s?(\+|or more|goals?|shots?|tackles?|fouls?|corners?|cards?|yellows?|assists?|saves?|interceptions?)/) || q.match(/(?:at least|over|more than|under|fewer than|less than|at most|by) (\d+)/) || q.match(/ (\d+) /);
    let n = digit ? +digit[1] : 1;
    for (const w of Object.keys(NUM)) if (!digit && q.includes(` ${w} `)) { n = NUM[w]; break; }
    if (/ (exactly|exact) /.test(q) || / \d ?- ?\d /.test(q)) return "I can't answer exact numbers here, only \"this many or more\" and \"fewer than\". For exact scores, open the match in Detailed mode.";
    let not = false;
    const cap = q.match(/ (?:under|less than|fewer than|below) (\d+)/), most = q.match(/ (?:at most|no more than) (\d+)/) || q.match(/ (\d+) or (?:fewer|less|under) /);
    if (cap) { n = +cap[1]; not = true; } else if (most) { n = +most[1] + 1; not = true; }
    else if (/ (not|won t|wont|doesn t|fails? to|no) /.test(q) && has("score", "goal", "assist", "shot", "tackle", "card", "booked") && !has("not lose", "won t lose", "not concede")) not = true;
    if (n < 1) return "That one is always certain. Try a bigger number.";
    const next = { comp: f.comp, home: f.home, away: f.away, not, n, who: "match", what: "goals" }, side = c => c === f.home ? "home" : "away";
    const count = has("corner") ? "corners" : has("yellow", "card", "booked", "booking") ? "yellows" : has("on target") ? "sot" : has("foul") ? "fouls" : null;
    if (who) {
      next.who = `p:${side(who.t)}:${who.i}`;
      next.what = has("assist") ? "assists" : has("tackle") ? "tackles" : has("intercept") ? "ints" : has("save") ? "saves" : has("on target") ? "sot" : has("shot", "shoot") ? "shots" : has("yellow", "card", "booked", "booking") ? "yellow" : has("fouled", "get foul", "win a foul", "fouls won") ? "fouled" : has("foul") ? "fouls" : has("goal", "score", "brace", "hat") ? "goals" : null;
      if (!next.what) return `I found ${who.p[0]}, but not what you want to know. Try goals, assists, shots, tackles, fouls, interceptions or cards.`;
      if ((who.p[1] === "GK") !== (next.what === "saves")) return who.p[1] === "GK" ? `${who.p[0]} is a goalkeeper, so I can only answer questions about saves.` : `${who.p[0]} isn't a goalkeeper, so there are no saves to predict.`;
    } else {
      const total = club.length > 1 && !has("win", "beat", "lose", " against ") || has("total", "both teams", "match");
      if (has("both teams", "btts")) next.what = "btts";
      else if (has("draw", "level") && !has("win or draw")) next.what = "draw";
      else if (count) { next.what = count; if (!total) next.who = side(first); if (!D.team[f.comp]) return "Corners, cards and fouls are covered in the Premier League and La Liga only."; }
      else if (has("clean sheet", "concede nothing", "not concede")) Object.assign(next, { what: "clean", who: side(first) });
      else if (has("to nil", "without conceding")) Object.assign(next, { what: "nil", who: side(first) });
      else if (has("not lose", "avoid defeat", "win or draw", "won t lose")) Object.assign(next, { what: "nolose", who: side(first) });
      else if (has("win", "beat")) { const by = q.match(/ by (\d+|one|two|three|four|five) /), m = by ? NUM[by[1]] || +by[1] : 1; Object.assign(next, { what: m > 1 ? "winby" : "win", who: side(first), n: m }); }
      else if (has("lose")) { const l = side(first); Object.assign(next, { what: "win", who: l === "home" ? "away" : "home" }); }
      else if (has("goal", "score")) { if (!total) next.who = side(first); }
      else return "I found the match, but not what you want to know. Try winning, goals, corners, cards or a player's name.";
      if (next.who === "match" && next.what === "goals" && !digit && !not && n === 1) next.n = 3;
    }
    Object.assign(A, next);
    return "";
  }
  function ask(text) {
    $("q").value = text;
    const e = parse(text);
    $("askhelp").textContent = e;
    if (!e) { if (A.comp !== S.comp) setComp(A.comp, true); drawBuilder(); $("answer").scrollIntoView({ block: "nearest" }); }
  }
  function drawIdeas() {
    const f = upcoming(S.comp).slice(0, 8), l = [], top = t => (P.players[t] || [])[0], v = z => `${name(z.home)} v ${name(z.away)}`;
    const pl = f.flatMap(z => [z.home, z.away].filter(top).map(t => [t, t === z.home ? z.away : z.home]));
    if (pl[0]) l.push(`Will ${top(pl[0][0])[0]} score against ${name(pl[0][1])}?`);
    if (pl[2]) l.push(`Will ${top(pl[2][0])[0]} get 3 or more shots?`);
    const tk = pl[1] && P.players[pl[1][0]].filter(p => p[1] !== "GK").sort((a, b) => b[IDX.tackles] - a[IDX.tackles])[0];
    if (tk) l.push(`Will ${tk[0]} make 3 or more tackles against ${name(pl[1][1])}?`);
    const big = f.map(z => [z, Maths.facts(Maths.matrix(z.p, D.rho))]).sort((a, b) => Math.max(b[1].home, b[1].away) - Math.max(a[1].home, a[1].away))[0];
    if (big) { const h = big[1].home > big[1].away; l.push(`Will ${name(h ? big[0].home : big[0].away)} beat ${name(h ? big[0].away : big[0].home)} by 2?`); }
    if (f[1]) l.push(D.team[S.comp] ? `${v(f[1])}: 10 or more corners?` : `${v(f[1])}: 3 or more goals?`);
    if (f[2]) l.push(`Will both teams score in ${v(f[2])}?`);
    if (f[3] && D.team[S.comp]) l.push(`${v(f[3])}: 5 or more yellow cards?`);
    $("ideas").replaceChildren(...l.map(t => el("button", { type: "button", onclick: () => ask(t) }, t)));
  }

  /* ---------- table and accuracy pages ---------- */
  function drawTable() {
    const c = S.comp, d = S.mode === "detailed";
    $("tablehead").textContent = D.tables[c] ? "Where the season is heading" : "How the clubs rate";
    if (!D.tables[c]) {
      $("tablenote").textContent = `This ranks the ${D.clubs[c].length} clubs here by how well they rate now. The free data doesn't have the full Champions League table.`;
      const l = D.clubs[c].map(t => [t, D.facts[c][t]]).sort((x, y) => y[1][3] - x[1][3]);
      $("table").replaceChildren(...table(["Club", "Elo rating", "Attack rank", "Defence rank"], l.map(([t, f]) => [name(t), f[3], ord(f[0]), ord(f[1])])).childNodes);
      return;
    }
    $("tablenote").textContent = "We played out the rest of the season 20,000 times. This is how often each thing happened.";
    const tint = (p, k) => el("td", { class: p < 0.005 ? "z" : k, css: { "--p": Math.round(p * 55) + "%" } }, p === 0 ? "\u2013" : pct(p));
    const head = ["Team", ...(d ? ["Played", "Goal diff."] : []), "Points now", "Points at the end", "Win the league", "Top four", "Go down"];
    $("table").replaceChildren(el("thead", {}, el("tr", {}, head.map(h => el("th", { scope: "col" }, h)))), el("tbody", {}, D.tables[c].map(r => el("tr", {}, el("td", {}, kit(r.team), name(r.team)),
      d ? [el("td", {}, String(r.played)), el("td", {}, (r.gd > 0 ? "+" : "") + r.gd)] : null, el("td", {}, String(r.pts)), el("td", {}, String(Math.round(r.proj))), tint(r.title, "s"), tint(r.top, "s"), tint(r.down, "d")))));
  }
  function drawProof() {
    const e = D.evaluation, q = D.asked, c = e.by_comp[S.comp], L = D.comps[S.comp];
    const tier = c.tiers.find(z => z.over === 0.7);
    const more = S.mode === "detailed", bk = e.bookmakers, ten = p => { const k = Math.round(p * 10); return k === Math.round(p * 1000) / 100 ? k : `about ${k}`; };
    const rw = (title, p, text) => el("div", { class: "rw" }, el("h3", {}, title), el("div", { class: "rwbar", role: "img", "aria-label": `Right ${pct(p)}, wrong ${pct(1 - p)}` },
      el("span", { css: { flex: `${p} 1 0` } }, `Right ${pct(p)}`), el("span", { css: { flex: `${1 - p} 1 0` } }, `Wrong ${100 - Math.round(p * 100)}%`)), el("p", { class: "note" }, text));
    fill($("proof"), rw("The result: win, draw or loss", c.hit, `It gets ${ten(c.hit)} in every 10 ${L} matches right. ${bk && S.comp !== "cl" ? `On the ${bk.n.toLocaleString()} Premier League and La Liga matches where we have both, bookmakers got ${(bk.bookmakers.hit * 100).toFixed(1)}% right and Footcast ${(bk.footcast.hit * 100).toFixed(1)}%.` : "For comparison, studies put bookmakers at about 52% to 55%."}`),
      S.comp === "en.1" && e.lineups ? el("p", { class: "note" }, `Adding the line-ups just before kick-off lifted it from ${(e.lineups.without / e.lineups.n * 100).toFixed(0)}% to ${(e.lineups.with / e.lineups.n * 100).toFixed(0)}% on the ${e.lineups.n} matches where we have them.`) : null,
      rw("The exact score", c.score_top1, "Like calling 2\u20131 and it finishes 2\u20131. Very hard for anyone."),
      more ? [el("p", { class: "lead" }, `Tested on ${c.n.toLocaleString()} ${L} matches since August ${e.seasons[0]}, each predicted using only what was known before that week. Always guessing a home win gets ${pct(c.home)}.`),
        el("h3", {}, "The surer it is, the more often it's right"), el("div", { class: "bars" }, c.tiers.map(z => bar(`Gave a team ${pct(z.over)}+ (${z.n})`, z.hit))),
        el("p", { class: "lead" }, `Safest call is an easier question: will a team win or draw? That came true ${pct(c.safe)} of the time, because two of the three results count as right.`),
        el("p", { class: "lead" }, "It almost never picks a draw, because a draw is rarely the single likeliest result, even though about one match in four ends level."),
        S.comp === "en.1" ? el("p", { class: "lead" }, `Player and match questions it rated 75% or higher came true ${pct(q.yes75)} of the time this season (${q.yes75_n.toLocaleString()} questions, including some on La Liga matches).`) : null] : null,
      D.live ? el("p", { class: "lead" }, `Since going live, across all competitions: ${D.live.hit} of ${D.live.n} results right.`) : null);
    const T = [["Counts", [["Goals scored and conceded", "Adjusted for the opponent, recent games count more"], ["Chances created", "Shots, shots on target and expected goals"], ["Home or away", "Home sides score about 20% more"], ["Long-term strength", "An Elo rating, like chess"], ["Recent form", "Compared with what was expected"], ["Corners", "Who usually wins the corner count. A sign of pressure that goals and shots miss"], ["Rest days", "And how strong each league is"], ["Who starts", "Premier League, when you mark who's missing"]]],
      ["Tested, didn't help", [["Last time they met", "Winners of the last meeting won the next 46.4%. The model already expected 46.2%"], ["Bogey teams", "Unbeaten in the last 5 or 6: won 56.5%, expected 55.6%. Too close to call it real"], ["Injury news a day early", "Line-ups work, guesses don't yet"], ["Referee", "No lasting home bias found"], ["Squad value", "Results already show it"], ["New managers", "Published studies find the bounce is mostly luck evening out"], ["Half-time scores and red cards", "No clear gain"], ["Winter, weekends, promoted clubs", "No difference"], ["Nothing left to play for", "Too few matches to be sure"]]],
      ["Watching", [["Betting odds", "Shown under each prediction to compare with. They never change it"], ["Match-fixing", "Monitors flag about 1 football match in 320, mostly outside the top leagues. It can\u2019t be predicted, so big odds moves get a warning instead"], ["Weather", "No data source reached so far"], ["Travel", "Mostly covered by home and away"]]]];
    $("factors").replaceChildren(...T.map(([h, l]) => el("div", {}, el("h3", {}, h), el("ul", {}, l.map(([a, b]) => el("li", {}, el("strong", {}, a), el("span", {}, b)))))));
    const rows = [Object.assign(["Footcast", e.footcast], { us: 1 }), ["Goals model alone", e.plain], ["Elo ratings", e.elo], ["Always guess a home win", e.base]];
    if (e.bookmakers) {
      rows.push([`Bookmakers (${e.bookmakers.n} matches)`, e.bookmakers.bookmakers], ["Footcast on those", e.bookmakers.footcast]);
    }
    $("versus").replaceChildren(table(["Method", "Right result", "Error score"], rows.map(r => Object.assign([r[0], (r[1].hit * 100).toFixed(1) + "%", r[1].logloss.toFixed(3)], { us: r.us }))));
    $("market").textContent = "Error score is log loss: lower is better, and it punishes being confidently wrong. " + (e.gain_ci[0] > 0 ? "The lead over the goals model is statistically solid. " : "The lead over the goals model is small enough that it could be luck. ") + (e.bookmakers ? "" : "It hasn't been compared with bookmaker odds yet, which are the toughest benchmark.");
    const label = k => k.startsWith("team_") ? "Match " + COUNT[k.slice(5)] : PSTAT[k][1][0].toUpperCase() + PSTAT[k][1].slice(1);
    $("kinds").replaceChildren(table(["Question", "Said", "Happened"], Object.entries(q.by).map(([k, v]) => [label(k), (v.said * 100).toFixed(1) + "%", (v.happened * 100).toFixed(1) + "%"])));
    $("stamp").textContent = `Updated ${new Date(D.updated).toLocaleString([], { dateStyle: "medium", timeStyle: "short" })}. Learned from ${D.matches.toLocaleString()} matches. Results up to: ${Object.entries(D.data_to).map(([k, v]) => `${D.comps[k]} ${when(v)}`).join(", ")}.`;
    $("recent").replaceChildren(...D.recent.filter(r => r.comp === S.comp).map(r => matchRow(r)));
  }
  function drawCalib() {
    for (const [id, data] of [["calib", D.evaluation.calibration], ["calib2", D.asked.calibration]]) {
      const box = $(id), W = box.clientWidth, H = 280, L = 44, B = 44, T = 10, R = 14;
      if (!W) continue;
      const s = (t, a, txt) => { const n = document.createElementNS("http://www.w3.org/2000/svg", t); for (const k in a) n.setAttribute(k, a[k]); if (txt) n.textContent = txt; return n; };
      const x = p => L + p * (W - L - R), y = p => H - B - p * (H - B - T), g = s("svg", { class: "cal", viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Predicted chance against how often it happened. The dots sit close to the diagonal." });
      for (const p of [0, 0.5, 1]) g.append(s("line", { class: "ax", x1: x(0), x2: x(1), y1: y(p), y2: y(p) }), s("text", { x: L - 8, y: y(p) + 5, "text-anchor": "end" }, p * 100 + "%"), s("text", { x: x(p), y: H - B + 20, "text-anchor": p === 1 ? "end" : "middle" }, p * 100 + "%"));
      g.append(s("line", { class: "ideal", x1: x(0), y1: y(0), x2: x(1), y2: y(1) }), s("text", { x: (L + W - R) / 2, y: H - 4, "text-anchor": "middle" }, "What it said (up the side: what happened)"), s("text", { x: x(0.28), y: y(0.6), "text-anchor": "middle" }, "Dashed line = perfect"));
      for (const c of data) { const o = s("circle", { cx: x(c.said), cy: y(c.happened), r: 7 }); o.append(s("title", {}, `Said ${pct(c.said)}, happened ${pct(c.happened)} (${c.n.toLocaleString()})`)); g.append(o); }
      box.replaceChildren(g);
    }
  }

  /* ---------- moving around ---------- */
  const slug = c => c.replace(/[^a-z0-9]+/g, "-");
  /* Every page opened adds a step, holding where the reader was: how far down, how many matches were showing, what was typed.
     The Back button and the phone's own back gesture both return to exactly that. */
  let depth = (history.state && history.state.d) || 0, step = false, blocked = false, here = "";
  const trail = [];  // only used where the browser doesn't let the page add steps, as in some embeds
  const spot = () => ({ d: depth, y: scrollY, shown: S.shown, out: [...S.out], sheet: [...S.sheet], a: { ...A }, q: $("q").value, help: $("askhelp").textContent, open: ["build", "newsbox", "anytwo"].filter(k => $(k).open), ufc: ufc.spot() });
  const keep = () => { try { history.replaceState(spot(), ""); } catch { blocked = true; } };
  const visit = fn => {
    keep();
    const was = { h: here, s: spot() };
    step = true;
    fn();
    if (step === "done" && blocked) trail.push(was);
    step = false;
  };
  const hash = h => {
    const fresh = step === true && h !== here;
    here = h;
    if (fresh) { depth++; step = "done"; }
    try { history[fresh && !blocked ? "pushState" : "replaceState"](fresh ? { d: depth } : { ...history.state, d: depth }, "", "#" + h); } catch { blocked = true; }
    $("backbar").hidden = !depth && S.view !== "game";
  };
  async function restore(h, s) {
    depth = s.d || 0;
    ufc.put(s.ufc);
    await route(h);
    if (s.a && !fights()) {
      S.shown = s.shown; drawFixtures();
      Object.assign(A, s.a); $("q").value = s.q; $("askhelp").textContent = s.help; for (const k of ["build", "newsbox", "anytwo"]) $(k).open = s.open.includes(k);
      for (const k of ["out", "sheet"]) { S[k].clear(); s[k].forEach(x => S[k].add(x)); }
      if (S.view === "game") drawMatch();
      if (S.view === "ask") drawBuilder();
    }
    scrollTo(0, s.y || 0);
  }
  const mark = () => hash(HASH[S.comp] + (S.view === "match" ? "" : S.view === "game" && fights() ? `-game-${ufc.slug()}` : S.view === "game" ? `-game-${slug(S.home)}-v-${slug(S.away)}` : "-" + S.view));
  const ufc = Ufc({ $, el, fill, pct, bar, line, table, fold, S, go: v => go(v), visit: f => visit(f) });
  const fights = () => S.comp === "ufc";
  function setComp(c, asking) {
    S.comp = c; S.shown = 10; S.out.clear(); S.sheet.clear();
    document.body.dataset.comp = HASH[c]; paint();
    press($("tabs"), { ...D.comps, ufc: "UFC" }, c, k => visit(() => { setComp(k); go(S.view); }), "tab-");
    if (c === "ufc") { if (S.view === "game" || S.view === "table") S.view = "match"; return; }
    const f = upcoming(c)[0];
    [S.home, S.away] = f ? [f.home, f.away] : D.clubs[c];
    if (!asking) { Object.assign(A, { comp: c, home: S.home, away: S.away, who: "match", what: "goals", n: 3, not: false }); $("q").value = ""; $("askhelp").textContent = ""; }
    if (S.view === "game" && !asking) S.view = "match";
    drawPick(); drawFixtures(); drawTable(); drawProof(); drawIdeas();
  }
  function go(v) {
    S.view = v;
    for (const k of [...Object.keys(VIEWS), "game"]) { $("v-" + k).hidden = fights() || k !== v; if (k !== "table") $("u-" + k).hidden = !fights() || k !== v; }
    press($("views"), fights() ? FIGHT : VIEWS, v === "game" ? "match" : v, k => visit(() => go(k)), "view-");
    mark();
    if (fights()) { const drawn = ufc.draw(v); scrollTo(0, 0); return drawn; }
    if (v === "game") drawMatch();
    if (v === "ask") drawBuilder();
    if (v === "proof") drawCalib();
    scrollTo(0, 0);
  }
  function setMode(m) {
    S.mode = m; store.set("footcast-mode", m);
    document.body.className = m;
    press($("mode"), { simple: "Simple", detailed: "Detailed" }, m, setMode, "mode-");
    if (fights()) ufc.draw(S.view);
    else if (S.home) { drawMatch(); drawFixtures(); drawTable(); drawProof(); drawCalib(); if (A.comp) drawAnswer(); }
  }
  $("pick").addEventListener("submit", e => { e.preventDefault(); visit(() => open({ home: $("home").value, away: $("away").value })); });
  $("home").addEventListener("change", e => { if (e.target.value === $("away").value) $("away").value = S.home; S.home = e.target.value; });
  $("away").addEventListener("change", e => { if (e.target.value === $("home").value) $("home").value = S.away; S.away = e.target.value; });
  $("back").addEventListener("click", () => {
    if (!depth) return visit(() => go("match"));  // came straight to this page from a link
    if (blocked) { const t = trail.pop(); return t ? restore(t.h, t.s) : go("match"); }
    history.back();
  });
  $("askthis").addEventListener("click", () => visit(() => { Object.assign(A, { comp: S.comp, home: S.home, away: S.away, who: "match", what: "goals", n: 3, not: false }); go("ask"); $("build").open = true; }));
  $("sheet").addEventListener("submit", e => { e.preventDefault(); if ($("paste").value.trim()) readSheet($("paste").value); });
  $("markout").addEventListener("click", () => { S.sheet.clear(); for (const t of [S.home, S.away]) for (const p of D.news.clubs[t] || []) if (p[2] >= 0.5) S.out.add(`${t}|${p[0]}`); drawMatch(); });
  $("clearout").addEventListener("click", () => { S.out.clear(); S.sheet.clear(); $("sheetsay").textContent = ""; drawMatch(); });
  $("more").addEventListener("click", () => { S.shown += 20; drawFixtures(); });
  $("askform").addEventListener("submit", e => { e.preventDefault(); if ($("q").value.trim()) ask($("q").value); });
  $("builder").addEventListener("submit", e => e.preventDefault());
  $("a-match").addEventListener("change", e => { [A.comp, A.home, A.away] = e.target.value.split("|"); A.not = false; A.who = "match"; A.what = "goals"; A.n = 3; drawBuilder(); });
  $("a-who").addEventListener("change", e => { A.not = false; A.who = e.target.value; A.what = kind() === "t" ? "win" : "goals"; A.n = kind() === "m" ? 3 : 1; drawBuilder(); });
  $("a-what").addEventListener("change", e => { A.not = false; A.what = e.target.value; const r = RANGE[kind()][A.what]; A.n = r ? Math.floor(r[0] + (r[1] - r[0]) * (kind() === "p" ? 0.2 : 0.4)) : 1; drawBuilder(); });
  $("a-n").addEventListener("change", e => { A.not = false; A.n = +e.target.value; drawAnswer(); });

  async function route(h = location.hash.slice(1)) {
    const c = Object.keys(HASH).find(k => h.startsWith(HASH[k])) || "en.1", rest = h.slice(HASH[c].length + 1);
    S.view = "match";
    if (c === "ufc") {
      setComp(c);
      if (rest.startsWith("game-")) { await ufc.load(); if (ufc.pick(rest.slice(5))) return go("game"); }
      return go(FIGHT[rest] ? rest : "match");
    }
    if (c !== S.comp || !S.home) setComp(c);
    const g = rest.match(/^game-(.+)-v-(.+)$/), pickClub = x => D.clubs[c].find(k => slug(k) === x);
    if (g && pickClub(g[1]) && pickClub(g[2]) && g[1] !== g[2]) return open({ home: pickClub(g[1]), away: pickClub(g[2]) });
    go(VIEWS[rest] ? rest : VIEWS[h] ? h : "match");
  }
  addEventListener("popstate", e => restore(location.hash.slice(1), e.state || {}));
  addEventListener("pagehide", keep);
  try { history.scrollRestoration = "manual"; } catch { /* not allowed in some embeds */ }
  const first = history.state;
  setMode(S.mode);
  first ? restore(location.hash.slice(1), first) : route();
  const sheets = async () => {
    if (document.hidden || fights() || !(await getSheets())) return;
    drawFixtures();
    if (S.view === "game") drawMatch();
    if (S.view === "ask") drawAnswer();
  };
  setInterval(sheets, 120000);
  sheets();
  const scores = async () => {
    if (document.hidden) return;
    if (fights()) { if (await ufc.live()) ufc.draw(S.view); return; }
    if (!(await getScores())) return;
    drawFixtures();
    if (S.view === "game") drawMatch();
  };
  setInterval(scores, 30000);
  document.addEventListener("visibilitychange", scores);
  scores();
  const ro = new ResizeObserver(drawCalib);
  ro.observe($("v-proof"));
})();
