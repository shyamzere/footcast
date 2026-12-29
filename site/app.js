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
  const HASH = { "en.1": "premier-league", "es.1": "la-liga", cl: "champions-league" };
  const VIEWS = { match: "Matches", ask: "Ask", table: "Table", proof: "Accuracy" };
  const at = (comp, c) => D.clubs[comp].indexOf(c);
  const live = f => !f.kickoff.includes("T") || new Date(f.kickoff + ":00Z") > Date.now() - 2 * 36e5;
  const upcoming = c => D.fixtures.filter(f => (!c || f.comp === c) && live(f));
  const fixture = (c, h, a) => D.fixtures.find(f => f.comp === c && f.home === h && f.away === a);
  const base = (c, h, a) => { const f = fixture(c, h, a); return f ? f.p : D.pairs[c][at(c, h)][at(c, a)]; };
  /* Team news: the share of each side's usual line-up that is out tilts the win chance. Same as footcast/lineups.py. */
  const gone = t => { const l = D.news.clubs[t] || [], all = l.reduce((x, p) => x + p[1], 0) || 1; return l.reduce((x, p) => x + (S.out.has(`${t}|${p[0]}`) ? p[1] : 0), 0) / all; };
  const chances = (c, h, a) => {
    const x = base(c, h, a);
    if (c !== "en.1" || !S.out.size) return x;
    const w = D.news.weight * (1 - D.news.usual) * (gone(a) - gone(h)), ph = x[2] * Math.exp(w), pa = (1 - x[2] - x[3]) * Math.exp(-w), n = ph + x[3] + pa;
    return [x[0], x[1], ph / n, x[3] / n];
  };
  const isOut = (t, p) => S.out.has(`${t}|${p[0]}`);
  const when = k => {
    const timed = k.includes("T"), d = timed ? new Date(k + ":00Z") : new Date(k + "T12:00:00"), o = { weekday: "short", day: "numeric", month: "short" };
    return d.toLocaleString([], timed ? { ...o, hour: "numeric", minute: "2-digit" } : o);
  };
  const S = { comp: "en.1", view: "match", home: "", away: "", shown: 10, out: new Set(), mode: store.get("footcast-mode") === "detailed" ? "detailed" : "simple" };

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
      if (miss.length) add(3, w === "home" ? "away" : "home", `${name(t)} could be without ${miss.slice(0, 2).map(z => z[0]).join(" and ")}. ${comp === "en.1" ? "Mark them out below to see the difference." : "That isn't counted in the win chance."}`);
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
  const shot = f => `${f.score[0]}\u2009\u2013\u2009${f.score[1]}`;
  const sayWin = (f, h, a) => Math.max(f.home, f.away) < 0.45 ? "Too close to call" : `${name(f.home >= f.away ? h : a)} to win`;

  /* ---------- match page ---------- */
  function drawMatch() {
    const { comp, home, away } = S, x = chances(comp, home, away), M = Maths.matrix(x, D.rho), f = Maths.facts(M), H = name(home), W = name(away), d = S.mode === "detailed";
    const top = Math.max(f.home, f.away), fx = fixture(comp, home, away);
    $("match").replaceChildren(
      el("p", { class: "conf" }, (fx ? when(fx.kickoff) : "Not on the fixture list, so this is a what-if") + (comp === "en.1" && gone(home) + gone(away) > 0 ? ". Changed for team news" : "")),
      el("div", { class: "big say" }, sayWin(f, home, away)),
      el("p", { class: "conf" }, top < 0.45 ? `${name(f.home >= f.away ? home : away)} have the slight edge at ${pct(top)}` : `${pct(top)} chance. ${top >= 0.75 ? "Very likely" : top >= 0.6 ? "Likely" : "Favourites, but far from certain"}`),
      el("div", { class: "sides" }, el("div", {}, el("h3", {}, H), d && el("p", {}, `${x[0].toFixed(2)} expected goals`)),
        el("div", {}, el("div", { class: "big" }, shot(f)), el("p", {}, "predicted score")), el("div", {}, el("h3", {}, W), d && el("p", {}, `${x[1].toFixed(2)} expected goals`))),
      split("wdl", f), el("div", { class: "key" }, el("span", {}, `${H} win`), el("span", {}, "Draw"), el("span", {}, `${W} win`)));

    const pm = D.results[comp].filter(r => (r[1] === at(comp, home) && r[2] === at(comp, away)) || (r[2] === at(comp, home) && r[1] === at(comp, away))).pop();
    const all = [[home, x[0], away], [away, x[1], home]].flatMap(([t, l, o]) => (P.players[t] || []).filter(p => !isOut(t, p)).map(p => [p[0], playerChance(p, "goals", 1, l, o) * p[2]])).sort((a, b) => b[1] - a[1]);
    const why = reasons(comp, home, away), safe = name(f.safe === "home" ? home : away);
    $("plain").replaceChildren(el("div", { class: "plain" },
      el("div", {}, el("div", { class: "safe" }, el("p", {}, "Safest call"), el("h3", {}, `${safe} won't lose`), el("p", {}, `${pct(f.safeP)} chance they win or draw`)),
        el("ul", { class: "lines-list" }, line("3 or more goals", `${pct(f.o25)} · ${f.o25 >= 0.55 ? "likely" : f.o25 <= 0.45 ? "less likely" : "about even"}`), line("Both teams score", `${pct(f.btts)} · ${f.btts >= 0.55 ? "likely" : f.btts <= 0.45 ? "less likely" : "about even"}`),
          all.length ? line("Most likely to score", `${all[0][0]}, ${pct(all[0][1])}`) : null, all.length > 1 ? line("Next most likely", `${all[1][0]}, ${pct(all[1][1])}`) : null,
          pm ? line("Last time they met", `${name(D.clubs[comp][pm[1]])} ${pm[3]}\u2013${pm[4]} ${name(D.clubs[comp][pm[2]])}`) : null),
        el("button", { type: "button", class: "go", onclick: () => { Object.assign(A, { comp, home, away, who: "match", what: "goals", n: 3, not: false }); go("ask"); } }, "Ask about this match")),
      el("div", {}, ...[[true, f.home >= f.away ? H : W], [false, f.home >= f.away ? W : H]].flatMap(([lead, who]) => {
        const l = why.filter(r => (r.who === (f.home >= f.away ? "home" : "away")) === lead).slice(0, d ? 6 : 3);
        return l.length ? [el("h2", {}, `Why ${who}${lead ? "" : " could do it"}`), el("ul", { class: "why" }, l.map(r => el("li", {}, r.text)))] : [];
      }))));
    drawMarket(fx, f);
    drawNews();
    if (d) detail(comp, home, away, x, M, f, fx);
  }
  function drawMarket(fx, f) {
    const box = $("marketview"), { comp, home, away } = S;
    if (!fx || !fx.market) {
      fill(box, el("p", { class: "note" }, comp === "cl" ? "Free odds cover the Premier League and La Liga only." : "No odds for this match yet. They usually appear a few days before kick-off."));
      return;
    }
    const m = fx.market, up = m[0] >= m[2], fav = up ? home : away, dog = up ? away : home, pf = Math.max(m[0], m[2]), pd = Math.min(m[0], m[2]), ours = [f.home, f.draw, f.away];
    const gap = Math.abs(m[0] - f.home) > Math.abs(m[2] - f.away) ? [home, m[0] - f.home] : [away, m[2] - f.away], close = pf - pd < 0.06, two = (n, p) => el("div", {}, el("p", {}, el("small", {}, n)), el("p", { class: "t" }, p));
    const bars = q => el("div", { class: "mini", role: "img", "aria-label": `Home ${pct(q[0])}, draw ${pct(q[1])}, away ${pct(q[2])}` }, q.map(p => el("span", { css: { flex: `${p} 1 0` } }, pct(p))));
    fill(box, el("div", { class: "mk" }, two(close ? "Slight favourites" : "Favourites", `${name(fav)}, ${pct(pf)}`), two("Underdogs", `${name(dog)}, ${pct(pd)}`)),
      el("div", { class: "pair" }, el("span", {}, "Betting market"), bars(m), el("span", {}, "Footcast"), bars(ours)),
      el("p", { class: "note gap2" }, Math.abs(gap[1]) >= 0.1 ? `They disagree about ${name(gap[0])}: the market gives them ${pct(Math.abs(gap[1]))} ${gap[1] > 0 ? "more" : "less"}. That's usually team news one side knows and the other doesn't, so check who's playing.` : "They broadly agree."),
      fx.moved >= 0.06 ? el("p", { class: "note" }, `The odds have moved by ${pct(fx.moved)} since they were first seen. Big moves are nearly always injuries or line-ups. Very rarely they are something worse, so treat this match with extra care.`) : null,
      el("p", { class: "note" }, `Odds from ${fx.source}, turned into chances with the bookmaker's cut taken out. ${D.market_weight ? `They count for ${pct(D.market_weight)} of the Footcast answer.` : "They don't change the Footcast answer yet."}`));
  }
  function drawSure() {
    const soon = upcoming(S.comp).filter(f => (new Date(f.kickoff.slice(0, 10)) - Date.now()) / 864e5 < (S.comp === "cl" ? 40 : 10)).map(f => [Math.max(f.p[2], 1 - f.p[2] - f.p[3]), f]).filter(z => z[0] >= 0.6).sort((a, b) => b[0] - a[0]).slice(0, 4);
    $("surebox").hidden = !soon.length;
    const t = D.evaluation.by_comp[S.comp].tiers.find(z => z.over === 0.6);
    $("surenote").textContent = `When it gave a team 60% or more, that team won ${pct(t.hit)} of the time (${t.n} ${D.comps[S.comp]} matches).`;
    $("sure").replaceChildren(...soon.map(([, f]) => fxRow(f, null, () => { S.home = f.home; S.away = f.away; drawPick(); scrollTo({ top: 0, behavior: "smooth" }); })));
  }
  function drawNews() {
    const { comp, home, away } = S, on = comp === "en.1";
    $("newsbox").hidden = !on;
    if (!on) return;
    $("newsnote").textContent = "Tap anyone who won't start and the prediction changes. Best done about an hour before kick-off, when line-ups come out: in testing that made predictions better, but guessing from injury news a day early didn't.";
    const flip = k => { S.out.has(k) ? S.out.delete(k) : S.out.add(k); drawMatch(); };
    $("newslist").replaceChildren(...[home, away].map(t => el("div", {}, el("h3", {}, name(t)), el("div", { class: "chips" }, (D.news.clubs[t] || []).slice(0, S.mode === "detailed" ? 16 : 11).map((p, i) => {
      const k = `${t}|${p[0]}`;
      return el("button", { type: "button", id: `out-${t === home ? "h" : "a"}-${i}`, "aria-pressed": String(S.out.has(k)), onclick: () => { flip(k); $(`out-${t === home ? "h" : "a"}-${i}`).focus(); } }, p[0], p[2] > 0 ? el("small", {}, p[2] >= 1 ? " injured" : " doubtful") : null);
    })))));
    const b = base(comp, home, away), x = chances(comp, home, away), was = [b[2], 1 - b[2] - b[3]], is = [x[2], 1 - x[2] - x[3]], hit = [home, away].some(t => gone(t) > 0);
    $("newsay").textContent = hit ? `${name(home)} ${pct(was[0])} \u2192 ${pct(is[0])}, ${name(away)} ${pct(was[1])} \u2192 ${pct(is[1])}` : "";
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
    $("models").replaceChildren(el("h3", {}, "What each model says"), ...(fx ? [table(["Model", H, "Draw", W], [["Goals scored", ...fx.views[0].map(pct)], ["Chances created", ...fx.views[1].map(pct)], ["Direct result", ...fx.views[2].map(pct)], Object.assign(["Final answer", pct(f.home), pct(f.draw), pct(f.away)], { us: true })]),
      el("p", { class: "note" }, "The final answer also uses form, rest and faster-reacting versions of the first two.")] : [el("p", { class: "note" }, "The breakdown is there for matches on the fixture list.")]));
    const out = [home, away].flatMap(t => (P.out[t] || []).slice(0, 5).map(z => [z[0], name(t), z[1]]));
    $("missing").replaceChildren(el("h3", {}, "Injured or doubtful"), out.length ? table(["Player", "Club", "News"], out) : el("p", { class: "note" }, comp === "es.1" ? "Injury news covers Premier League clubs only." : "No injury news for these clubs."));
    $("form").replaceChildren(el("h3", {}, "Recent matches"), ...[home, away].map(t => el("div", {}, table([name(t), "", ""], D.form[t].slice(-5).reverse().map(r => [`${r[3]} (${r[2] ? "home" : "away"})`, `${r[4]}\u2013${r[5]}`, when(r[0])])))));
    const i = at(comp, home), j = at(comp, away), met = D.results[comp].filter(r => (r[1] === i && r[2] === j) || (r[1] === j && r[2] === i)).slice(-6).reverse();
    $("h2h").replaceChildren(el("h3", {}, "When they last met"), met.length ? table(["Match", "Score", "Date"], met.map(r => [`${name(D.clubs[comp][r[1]])} v ${name(D.clubs[comp][r[2]])}`, `${r[3]}\u2013${r[4]}`, new Date(Date.UTC(2018, 0, 1 + r[0], 12)).toLocaleDateString([], { day: "numeric", month: "short", year: "numeric" })]))
      : el("p", { class: "note" }, "No meetings in this competition since 2022. Past meetings are shown for interest. They add nothing once team strength is known, so the model leaves them out."));
    const rows = [[home, x[0], away], [away, x[1], home]].flatMap(([t, l, o]) => (P.players[t] || []).filter(p => !isOut(t, p)).slice(0, 11).map(p => ({ t, p, v: ["goals", "assists", "shots", "tackles", "yellow"].map((s, k) => p[1] === "GK" ? null : playerChance(p, s, [1, 1, 2, 2, 1][k], l, o) * p[2]) }))).filter(r => r.v[0] != null).sort((a, b) => b.v[0] - a.v[0]);
    $("playerbox").hidden = !rows.length;
    $("playernote").textContent = "Chance of each happening in this match, allowing for how much each player has been playing. Premier League clubs only.";
    $("players").replaceChildren(el("thead", {}, el("tr", {}, ["Player", "Club", "Scores", "Assists", "2+ shots", "2+ tackles", "Booked"].map((h, k) => el("th", { scope: "col", class: k === 1 ? "o" : null }, h)))),
      el("tbody", {}, rows.map(r => el("tr", {}, el("td", {}, r.p[0]), el("td", { class: "o" }, name(r.t)), r.v.map(v => el("td", { class: "s", css: { "--p": Math.round(v * 60) + "%" } }, pct(v)))))));
  }

  function fxRow(f, result, onclick) {
    const won = f.score ? (o => (f.score[0] > f.score[1] ? o.home : f.score[0] === f.score[1] ? o.draw : o.away) === Math.max(o.home, o.draw, o.away))(Maths.facts(Maths.matrix(f.p, D.rho))) : null;
    const s = Maths.facts(Maths.matrix(f.p, D.rho)), d = S.mode === "detailed", top = Math.max(s.home, s.away);
    const said = d ? `${pct(s.home)} / ${pct(s.draw)} / ${pct(s.away)}` : `${sayWin(s, f.home, f.away)}, ${pct(top)}`;
    return el(onclick ? "button" : "div", { class: "fx", ...(onclick ? { type: "button", onclick } : {}) },
      el("span", { class: "t" }, el("span", {}, `${name(f.home)} v ${name(f.away)}`), el("em", {}, result || `${s.score[0]}\u2013${s.score[1]}`)), split("mini", s),
      el("span", { class: "m" }, el("span", {}, result ? el("strong", { class: won ? "yes" : "no" }, won ? "Right" : "Wrong") : null, result ? ` Picked ${name(s.home >= s.away ? f.home : f.away)}${d ? ` (${said})` : `, ${pct(top)}`}` : said), el("span", {}, when(f.kickoff || f.date))));
  }
  function drawFixtures() {
    const list = upcoming(S.comp);
    $("fixnote").textContent = "Tap a match to see the full prediction. " + (S.comp === "cl" ? "The free data lists only matches with an English club, so use the menus at the top for any others." : S.comp === "es.1" ? "Dates further out can move." : "Times are in your time zone.");
    $("fixtures").replaceChildren(...(list.length ? list.slice(0, S.shown).map(f => fxRow(f, null, () => { S.home = f.home; S.away = f.away; drawPick(); scrollTo({ top: 0, behavior: "smooth" }); })) : [el("p", {}, "No upcoming matches in the data right now.")]));
    $("more").hidden = S.shown >= list.length;
  }
  function drawPick() {
    for (const s of ["home", "away"]) { $(s).replaceChildren(...D.clubs[S.comp].map(c => el("option", { value: c }, name(c)))); $(s).value = S[s]; }
    drawMatch();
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
    fill($("answer"), el("h3", {}, r.q), el("div", { class: "big" }, pct(r.p)), el("p", { class: "word" }, words(r.p)),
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
    if (!e) { if (A.comp !== S.comp) setComp(A.comp, true); drawBuilder(); $("answer").scrollIntoView({ block: "nearest", behavior: "smooth" }); }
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
    $("table").replaceChildren(el("thead", {}, el("tr", {}, head.map(h => el("th", { scope: "col" }, h)))), el("tbody", {}, D.tables[c].map(r => el("tr", {}, el("td", {}, name(r.team)),
      d ? [el("td", {}, String(r.played)), el("td", {}, (r.gd > 0 ? "+" : "") + r.gd)] : null, el("td", {}, String(r.pts)), el("td", {}, String(Math.round(r.proj))), tint(r.title, "s"), tint(r.top, "s"), tint(r.down, "d")))));
  }
  function drawProof() {
    const e = D.evaluation, q = D.asked, c = e.by_comp[S.comp], L = D.comps[S.comp];
    const tier = c.tiers.find(z => z.over === 0.7);
    const more = S.mode === "detailed", ten = p => { const k = Math.round(p * 10); return k === Math.round(p * 1000) / 100 ? k : `about ${k}`; };
    const rw = (title, p, text) => el("div", { class: "rw" }, el("h3", {}, title), el("div", { class: "rwbar", role: "img", "aria-label": `Right ${pct(p)}, wrong ${pct(1 - p)}` },
      el("span", { css: { flex: `${p} 1 0` } }, `Right ${pct(p)}`), el("span", { css: { flex: `${1 - p} 1 0` } }, `Wrong ${100 - Math.round(p * 100)}%`)), el("p", { class: "note" }, text));
    fill($("proof"), rw("The result: win, draw or loss", c.hit, `It gets ${ten(c.hit)} in every 10 ${L} matches right. For comparison, studies put bookmakers at about 52% to 55%.`),
      rw("The exact score", c.score_top1, "Like calling 2\u20131 and it finishes 2\u20131. Very hard for anyone."),
      more ? [el("p", { class: "lead" }, `Tested on ${c.n.toLocaleString()} ${L} matches since August ${e.seasons[0]}, each predicted using only what was known before that week. Always guessing a home win gets ${pct(c.home)}.`),
        el("h3", {}, "The surer it is, the more often it's right"), el("div", { class: "bars" }, c.tiers.map(z => bar(`Gave a team ${pct(z.over)}+ (${z.n})`, z.hit))),
        el("p", { class: "lead" }, `Safest call is an easier question: will a team win or draw? That came true ${pct(c.safe)} of the time, because two of the three results count as right.`),
        el("p", { class: "lead" }, "It almost never picks a draw, because a draw is rarely the single likeliest result, even though about one match in four ends level."),
        S.comp === "en.1" ? el("p", { class: "lead" }, `Player and match questions it rated 75% or higher came true ${pct(q.yes75)} of the time this season (${q.yes75_n.toLocaleString()} questions, including some on La Liga matches).`) : null] : null,
      D.live ? el("p", { class: "lead" }, `Since going live, across all competitions: ${D.live.hit} of ${D.live.n} results right.`) : null);
    const T = [["Counts", [["Goals scored and conceded", "Adjusted for the opponent, recent games count more"], ["Chances created", "Shots, shots on target and expected goals"], ["Home or away", "Home sides score about 20% more"], ["Long-term strength", "An Elo rating, like chess"], ["Recent form", "Compared with what was expected"], ["Corners", "Who usually wins the corner count. A sign of pressure that goals and shots miss"], ["Rest days", "And how strong each league is"], ["Who starts", "Premier League, when you mark who's missing"]]],
      ["Tested, didn't help", [["Last time they met", "Winners of the last meeting won the next 46.4%. The model already expected 46.2%"], ["Bogey teams", "Unbeaten in the last 5 or 6: won 56.5%, expected 55.6%. Too close to call it real"], ["Injury news a day early", "Line-ups work, guesses don't yet"], ["Referee", "No lasting home bias found"], ["Squad value", "Results already show it"], ["New managers", "Published studies find the bounce is mostly luck evening out"], ["Half-time scores and red cards", "No clear gain"], ["Winter, weekends, promoted clubs", "No difference"], ["Nothing left to play for", "Too few matches to be sure"]]],
      ["Watching", [["Betting odds", "Shown beside each prediction. They join it only once tested on past seasons"], ["Match-fixing", "Monitors flag about 1 football match in 320, mostly outside the top leagues. It can\u2019t be predicted, so big odds moves get a warning instead"], ["Weather", "No data source reached so far"], ["Travel", "Mostly covered by home and away"]]]];
    $("factors").replaceChildren(...T.map(([h, l]) => el("div", {}, el("h3", {}, h), el("ul", {}, l.map(([a, b]) => el("li", {}, el("strong", {}, a), el("span", {}, b)))))));
    const rows = [Object.assign(["Footcast", e.footcast], { us: 1 }), ["Goals model alone", e.plain], ["Elo ratings", e.elo], ["Always guess a home win", e.base]];
    if (e.bookmakers) {
      rows.push([`Bookmakers (${e.bookmakers.n} matches)`, e.bookmakers.bookmakers], ["Footcast on those", e.bookmakers.footcast]);
      if (e.bookmakers.tested) rows.push([`Both together (${e.bookmakers.tested.n} matches)`, e.bookmakers.tested.blend]);
    }
    $("versus").replaceChildren(table(["Method", "Right result", "Error score"], rows.map(r => Object.assign([r[0], (r[1].hit * 100).toFixed(1) + "%", r[1].logloss.toFixed(3)], { us: r.us }))));
    $("market").textContent = "Error score is log loss: lower is better, and it punishes being confidently wrong. " + (e.gain_ci[0] > 0 ? "The lead over the goals model is statistically solid. " : "The lead over the goals model is small enough that it could be luck. ") + (e.bookmakers ? "" : "It hasn't been compared with bookmaker odds yet, which are the toughest benchmark.");
    const label = k => k.startsWith("team_") ? "Match " + COUNT[k.slice(5)] : PSTAT[k][1][0].toUpperCase() + PSTAT[k][1].slice(1);
    $("kinds").replaceChildren(table(["Question", "Said", "Happened"], Object.entries(q.by).map(([k, v]) => [label(k), (v.said * 100).toFixed(1) + "%", (v.happened * 100).toFixed(1) + "%"])));
    $("stamp").textContent = `Updated ${new Date(D.updated).toLocaleString([], { dateStyle: "medium", timeStyle: "short" })}. Learned from ${D.matches.toLocaleString()} matches. Results up to: ${Object.entries(D.data_to).map(([k, v]) => `${D.comps[k]} ${when(v)}`).join(", ")}.`;
    $("recent").replaceChildren(...D.recent.filter(r => r.comp === S.comp).map(r => fxRow(r, `${r.score[0]}\u2013${r.score[1]}`)));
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
  function drawTabs() { press($("tabs"), D.comps, S.comp, c => setComp(c), "tab-"); }
  function setComp(c, asking) {
    S.comp = c; S.shown = 10; S.out.clear();
    document.body.dataset.comp = HASH[c];
    const f = upcoming(c)[0];
    [S.home, S.away] = f ? [f.home, f.away] : D.clubs[c];
    if (!asking) { Object.assign(A, { comp: c, home: S.home, away: S.away, who: "match", what: "goals", n: 3, not: false }); $("q").value = ""; $("askhelp").textContent = ""; }
    mark();
    drawTabs(); drawPick(); drawFixtures(); drawSure(); drawTable(); drawProof(); drawIdeas();
    if (S.view === "ask" && !asking) drawBuilder();
  }
  const mark = () => hash(HASH[S.comp] + (S.view === "match" ? "" : "-" + S.view));
  const hash = h => { try { history.replaceState(null, "", "#" + h); } catch { /* not allowed in some embeds */ } };
  function go(v) {
    S.view = v;
    for (const k of Object.keys(VIEWS)) $("v-" + k).hidden = k !== v;
    press($("views"), VIEWS, v, go, "view-");
    mark();
    if (v === "ask") drawBuilder();
    if (v === "proof") drawCalib();
    scrollTo(0, 0);
  }
  function setMode(m) {
    S.mode = m; store.set("footcast-mode", m);
    document.body.className = m;
    press($("mode"), { simple: "Simple", detailed: "Detailed" }, m, setMode, "mode-");
    if (S.home) { drawMatch(); drawFixtures(); drawSure(); drawTable(); drawProof(); drawCalib(); if (A.comp) drawAnswer(); }
  }
  $("pick").addEventListener("submit", e => e.preventDefault());
  $("home").addEventListener("change", e => { if (e.target.value === S.away) S.away = S.home; S.home = e.target.value; drawPick(); });
  $("away").addEventListener("change", e => { if (e.target.value === S.home) S.home = S.away; S.away = e.target.value; drawPick(); });
  $("swap").addEventListener("click", () => { [S.home, S.away] = [S.away, S.home]; drawPick(); });
  $("markout").addEventListener("click", () => { for (const t of [S.home, S.away]) for (const p of D.news.clubs[t] || []) if (p[2] >= 0.5) S.out.add(`${t}|${p[0]}`); drawMatch(); });
  $("clearout").addEventListener("click", () => { S.out.clear(); drawMatch(); });
  $("more").addEventListener("click", () => { S.shown += 20; drawFixtures(); });
  $("askform").addEventListener("submit", e => { e.preventDefault(); if ($("q").value.trim()) ask($("q").value); });
  $("builder").addEventListener("submit", e => e.preventDefault());
  $("a-match").addEventListener("change", e => { [A.comp, A.home, A.away] = e.target.value.split("|"); A.not = false; A.who = "match"; A.what = "goals"; A.n = 3; drawBuilder(); });
  $("a-who").addEventListener("change", e => { A.not = false; A.who = e.target.value; A.what = kind() === "t" ? "win" : "goals"; A.n = kind() === "m" ? 3 : 1; drawBuilder(); });
  $("a-what").addEventListener("change", e => { A.not = false; A.what = e.target.value; const r = RANGE[kind()][A.what]; A.n = r ? Math.floor(r[0] + (r[1] - r[0]) * (kind() === "p" ? 0.2 : 0.4)) : 1; drawBuilder(); });
  $("a-n").addEventListener("change", e => { A.not = false; A.n = +e.target.value; drawAnswer(); });
  const where = () => {
    const h = location.hash.slice(1), c = Object.keys(HASH).find(k => h.startsWith(HASH[k])), v = Object.keys(VIEWS).find(k => h.endsWith("-" + k) || h === k);
    return [c || "en.1", v || "match"];
  };
  const route = () => { const [c, v] = where(); S.view = v; if (c !== S.comp) setComp(c); go(v); };
  addEventListener("hashchange", route);

  setMode(S.mode);
  const [c0, v0] = where();
  S.view = v0;
  setComp(c0);
  go(v0);
  const ro = new ResizeObserver(drawCalib);
  ro.observe($("v-proof"));
})();
