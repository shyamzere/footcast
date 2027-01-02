"use strict";
/* The sums behind every number on the page. Python has the same ones; tests/test_site.py checks that they agree. */
const Maths = (() => {
  const N = 11;
  const pois = (k, l) => { let p = Math.exp(-l); for (let i = 1; i <= k; i++) p *= l / i; return p; };
  const poisTail = (n, l) => { let s = 0; for (let k = 0; k < n; k++) s += pois(k, l); return Math.max(0, 1 - s); };

  /* Chance of every scoreline. x = [home goals, away goals, home win chance, draw chance]. */
  const side = (i, j) => i > j ? 0 : i === j ? 1 : 2;
  const totals = M => { const got = [0, 0, 0]; M.forEach((r, i) => r.forEach((p, j) => { got[side(i, j)] += p; })); return got; };
  function raw(lh, la, rho) {
    const M = [];
    const floor = Math.max(-0.9 / Math.max(lh, la, 1), lh * la > 1 ? -0.9 / (lh * la) : -0.9), r = Math.max(rho, floor);
    for (let i = 0; i < N; i++) {
      M.push([]);
      for (let j = 0; j < N; j++) {
        let p = pois(i, lh) * pois(j, la);
        if (i === 0 && j === 0) p *= 1 - lh * la * r;
        if (i === 0 && j === 1) p *= 1 + lh * r;
        if (i === 1 && j === 0) p *= 1 + la * r;
        if (i === 1 && j === 1) p *= 1 - r;
        M[i].push(p);
      }
    }
    return M;
  }
  function matrix(x, rho) {
    const M = raw(x[0], x[1], rho), want = [x[2], x[3], 1 - x[2] - x[3]], got = totals(M);
    return M.map((row, i) => row.map((p, j) => p * want[side(i, j)] / got[side(i, j)]));
  }
  /* The same for a match in progress: the goals so far plus the goals still to come. Same as footcast/live.py.
     n = { score: [2, 1], minute, added, half, reds: [0, 0] }, k = the measured settings from data.json. */
  function left(n, k) {
    if (n.half) return 1 - k.share;
    const t = Math.min(Math.max(n.minute, 0), 90) / 90, a = 4 * k.share - 1, b = 4 - 8 * k.share, end = (a + b) * k.late / 90;
    return (1 - a * t - b * t * t / 2) * (1 - end) + end * (t === 1 ? Math.exp(-n.added / k.late) : 1);
  }
  function live(x, rho, n, k) {
    const r = left(n, k), [h, a] = n.score, red = n.reds.map(z => Math.min(z, 3)), push = g => g > 0 ? k.lead : g < 0 ? k.chase : 1;
    const lh = x[0] * r * k.red ** red[0] * k.against ** red[1] * push(h - a), la = x[1] * r * k.red ** red[1] * k.against ** red[0] * push(a - h);
    const base = totals(raw(x[0], x[1], rho)), w = [x[2], x[3], 1 - x[2] - x[3]].map((p, i) => Math.pow(p * (base[0] + base[1] + base[2]) / base[i], r));
    const F = Array.from({ length: N + h }, () => Array(N + a).fill(0));
    let all = 0;
    raw(lh, la, rho).forEach((row, i) => row.forEach((p, j) => { all += F[i + h][j + a] = p * w[side(i + h, j + a)]; }));
    return F.map(row => row.map(p => p / all));
  }
  const sum = (M, f) => { let s = 0; M.forEach((r, i) => r.forEach((p, j) => { if (f(i, j)) s += p; })); return s; };
  function facts(M) {
    const home = sum(M, (i, j) => i > j), draw = sum(M, (i, j) => i === j), away = sum(M, (i, j) => i < j);
    const f = { home, draw, away, o15: sum(M, (i, j) => i + j > 1), o25: sum(M, (i, j) => i + j > 2), o35: sum(M, (i, j) => i + j > 3),
      btts: sum(M, (i, j) => i && j), csh: sum(M, (i, j) => !j), csa: sum(M, (i, j) => !i), top: [0, 0], best: 0, score: [0, 0], scoreP: 0 };
    f.pick = home >= draw && home >= away ? "home" : away >= draw ? "away" : "draw";
    M.forEach((r, i) => r.forEach((p, j) => {
      if (p > f.best) { f.best = p; f.top = [i, j]; }
      if ((i > j ? "home" : i === j ? "draw" : "away") === f.pick && p > f.scoreP) { f.scoreP = p; f.score = [i, j]; }
    }));
    /* too close to call: show the likeliest score of all, which is usually level, instead of a coin-toss winner */
    if (Math.max(home, away) < 0.45) { f.score = f.top; f.scoreP = f.best; }
    f.three = M.flatMap((r, i) => r.map((p, j) => [p, i, j])).sort((x, y) => y[0] - x[0]).slice(0, 3);
    f.safe = home >= away ? "home" : "away";
    f.safeP = Math.max(home, away) + draw;
    return f;
  }
  /* Chance of n or more, negative binomial with mean mu and spread d. */
  function nbTail(mu, n, d) {
    mu = Math.max(mu, 1e-9);
    let p = Math.pow(d / (d + mu), d), s = 0;
    for (let k = 0; k < n; k++) { s += p; p *= (k + d) / (k + 1) * mu / (d + mu); }
    return Math.max(0, 1 - s);
  }
  /* Average over a player's recent minutes, plus one imaginary part-match. */
  const mix = (mins, spare, f) => { const x = [...mins, spare]; return x.reduce((s, m) => s + f(m), 0) / x.length; };
  /* ---------- team sheets: who of a club's usual players is starting? ---------- */
  const words = n => n.replace(/ø/gi, "o").replace(/ß/g, "ss").replace(/ı/g, "i").replace(/[łŁ]/g, "l").normalize("NFKD").replace(/[^\x00-\x7f]/g, "").toLowerCase().split(/[^a-z]+/).filter(Boolean);
  function starts(short, full, eleven) {
    const mine = words(short), whole = words(full || short), long = whole.filter(w => w.length > 2), end = l => l[l.length - 1];
    return eleven.some(them => new Set(them.filter(w => long.includes(w))).size >= 2
      || (them.length > 1 && them.every(w => whole.includes(w)))  /* the same words in another order, like Tanaka Ao */
      || (them.length === 1 ? mine.includes(them[0]) || long.includes(them[0])  /* known by one name, like Rodri */
        : [end(mine), end(whole)].includes(end(them)) && them[0][0] === (whole.length > 1 ? whole : mine)[0][0] ? true  /* Josh King and Joshua King */
        : (!full || whole.length === 1) && [end(them), them[0]].includes(end(mine))));  /* his full name isn't known, so the surname has to do */
  }
  /* regulars are [name, worth, chance he is out, full name] */
  function missing(regulars, names) {
    const eleven = names.map(words).filter(w => w.length), all = regulars.reduce((s, r) => s + r[1], 0) || 1, out = regulars.filter(r => !starts(r[0], r[3], eleven));
    return { share: out.reduce((s, r) => s + r[1], 0) / all, out: out.map(r => r[0]), known: regulars.length - out.length };
  }
  /* { home: [names], away: [names] } once both full elevens are named, else null */
  function elevens(d) {
    const o = {};
    for (const s of (d && d.rosters) || []) {
      const l = (s.roster || []).filter(p => p.starter === true).map(p => String((p.athlete || {}).displayName || "").slice(0, 60)).filter(Boolean);
      if (l.length === 11 && (s.homeAway === "home" || s.homeAway === "away")) o[s.homeAway] = l;
    }
    return o.home && o.away ? o : null;
  }
  return { elevens, missing, starts, words, matrix, live, facts, sum, nbTail, poisTail, mix };
})();
if (typeof module !== "undefined") module.exports = Maths;
