# Footcast

Predicts Premier League, La Liga and Champions League matches, in plain words or in full detail.

- **Simple mode**: who should win, how sure it is, the safest call, and why
- **Detailed mode**: every scoreline, goals, corners, cards, player chances, injuries, form and what each model thinks
- **Ask**: "Will Haaland score 2 or more?", "Man United v Sunderland: 10 or more corners?"
- **Line-ups**: confirmed Premier League line-ups are picked up before kick-off and the page updates by itself. You can also try your own
- **Three competitions**, each with its own fixtures, table and accuracy record
- **Table**: the rest of the season played out 20,000 times

## How it works

1. **Data** (`footcast/data.py`): 53,000+ matches. The big five leagues go back to 2004 with shots, and Premier League matches have expected goals (xG) and full player stats.
2. **Goals model** (`footcast/model.py`): a Dixon-Coles model gives every club an attack and defence strength, fitted four ways: on goals or on chance quality, with a long or short memory.
3. **Learning layer** (`footcast/learn.py`): one model learns to predict goals from those four views plus Elo, form, corners and rest. Four more predict the result directly: boosted trees, random trees, a regression and a small neural network. The final answer is the average of all five.
4. **Team news** (`footcast/lineups.py`): missing regulars tilt the win chance. `footcast/teamsheets.py` looks for confirmed line-ups every ten minutes on match days, in the 100 minutes before kick-off. Every factor tested, including past meetings, is in `research/README.md`.
5. **Questions** (`footcast/props.py`): player and team counts, adjusted for opponent and minutes played.
6. **Site** (`site/`): plain HTML, CSS and JavaScript reading one `data.json`. No server.

## How good is it

Tested on 2,244 matches from August 2024 to 27 December 2026, each predicted only from what was known before that week. Settings were chosen on earlier seasons.

| Method | Win, draw or loss right | Log loss (lower is better) |
|---|---|---|
| **Footcast** | **52.9%** | **0.977** |
| Goals model alone | 52.6% | 0.980 |
| Elo ratings | 52.9% | 0.985 |
| Always guess a home win | 44.9% | 1.067 |

| | Result right | Exact score right | Safest call (win or draw) |
|---|---|---|---|
| Premier League | 50.2% | 12% | 77% |
| La Liga | 53.3% | 16% | 78% |
| Champions League | 58.6% | 7% | 75% |

- **With confirmed line-ups**, Premier League results went from 50.4% to 51.0% right on 770 matches, using a weight learned only from earlier seasons.
- When it gave a team 70% or more, that team won 79% of the time (322 matches).
- Player and match questions rated 75% or higher came true about 83% of the time this season.
- The lead over the goals model alone could still be luck (95% interval for the log loss gain: -0.002 to +0.008).
- The Premier League has become harder to call. The same method got 55% right on 2016-17 to 2023-24, though those seasons helped choose the settings.
- For scale, published studies put bookmakers at about 52% to 55%.

## Live matches

While a match is on, the page asks ESPN's public score feed every 30 seconds and reworks the chances from the score, the time left and any red cards. The feed is undocumented: if it stops, the page shows the prediction from before kick-off.

## Betting odds

`footcast/odds.py` reads average prices from football-data.co.uk. The odds are shown under each prediction to compare with. They never change it: every prediction is Footcast's own.

**First comparison (29 December 2026):** on the same 1,862 Premier League and La Liga matches, bookmakers' early prices got 53.1% of results right and Footcast 51.8%. The best mix of the two gave the odds all the weight, so mixing them in would mean copying the bookmakers.

Until the live file has a round, `data/odds_seed.json` holds a hand-collected set for one round.

## Run it

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
python -m footcast.export          # download, train, test, write site/data.json (a few minutes)
python -m http.server -d site 8000 # open http://localhost:8000
python -m pytest
```

## Put it online

1. Create an empty GitHub repo called `footcast`. GitHub Pages needs it to be public on a free account.
2. In the repo: Settings, Pages, Source: **GitHub Actions**.
3. Push:

```bash
git remote add origin https://github.com/shyamzere/footcast.git
git push -u origin main
```

`.github/workflows/update.yml` then retrains and redeploys twice a day. It also records each prediction before kick-off in `data/ledger.json`, so the site builds a public track record nobody can edit after the fact without it showing in the git history.

## Known gaps

- This season's Champions League data only has matches involving English clubs.
- Player questions cover Premier League clubs only. Corners, cards and fouls cover the Premier League and La Liga.
- Missing players change the win chance only once line-ups are in (or you mark them), and only in the Premier League. The line-up feed is ESPN's public but undocumented one, so it could change without notice. If it does, the normal prediction stays. Injury news alone, a day early, didn't improve predictions.
- Counts run a few points low this season, as shots and cards are up across the league. The Accuracy page shows by how much.
- Total shots were left out: the numbers weren't good enough.
- La Liga table ties use goal difference, not head-to-head.

## Data credits

[openfootball](https://github.com/openfootball), [datasets/football-datasets](https://github.com/datasets/football-datasets), [vaastav/Fantasy-Premier-League](https://github.com/vaastav/Fantasy-Premier-League), [olbauday/FPL-Core-Insights](https://github.com/olbauday/FPL-Core-Insights). Font: Barlow (OFL).
