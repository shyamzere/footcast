# Footcast

Predicts Premier League, La Liga and Champions League matches, in plain words or in full detail.

- **Simple mode**: who should win, how sure it is, the safest call, and why
- **Detailed mode**: every scoreline, goals, corners, cards, player chances, injuries, form and what each model thinks
- **Ask**: "Will Haaland score 2 or more?", "Man United v Sunderland: 10 or more corners?"
- **Who's missing**: mark players out and the prediction moves by a measured amount
- **Three competitions**, each with its own fixtures, table and accuracy record
- **Table**: the rest of the season played out 20,000 times

## How it works

1. **Data** (`footcast/data.py`): 40,000+ matches. The big five leagues go back to 2011 with shots, and Premier League matches have expected goals (xG) and full player stats.
2. **Goals model** (`footcast/model.py`): a Dixon-Coles model gives every club an attack and defence strength, fitted four ways: on goals or on chance quality, with a long or short memory.
3. **Learning layer** (`footcast/learn.py`): one model learns to predict goals from those four views plus Elo, form, corners and rest. A second learns to predict the result directly. The final answer is the average.
4. **Team news** (`footcast/lineups.py`): missing regulars tilt the win chance. Every factor tested, including past meetings, is in `research/README.md`.
5. **Questions** (`footcast/props.py`): player and team counts, adjusted for opponent and minutes played.
6. **Site** (`site/`): plain HTML, CSS and JavaScript reading one `data.json`. No server.

## How good is it

Tested on 2,244 matches from August 2024 to 27 December 2026, each predicted only from what was known before that week. Settings were chosen on earlier seasons.

| Method | Win, draw or loss right | Log loss (lower is better) |
|---|---|---|
| **Footcast** | **52.9%** | **0.977** |
| Goals model alone | 52.6% | 0.980 |
| Elo ratings | 52.8% | 0.985 |
| Always guess a home win | 44.9% | 1.066 |

| | Result right | Exact score right | Safest call (win or draw) |
|---|---|---|---|
| Premier League | 49% | 12% | 76% |
| La Liga | 53% | 16% | 78% |
| Champions League | 60% | 8% | 76% |

- When it gave a team 70% or more, that team won 80% of the time (310 matches).
- Player and match questions rated 75% or higher came true about 83% of the time this season.
- The lead over the goals model alone could still be luck (95% interval for the log loss gain: -0.002 to +0.008).
- For scale, published studies put bookmakers at about 52% to 55%.

## Betting odds

`footcast/odds.py` reads average prices from football-data.co.uk. It shows favourites and underdogs, scores the bookmakers on the same matches, and works out how much weight the market deserves. The market only joins the final answer if the blend beats Footcast on seasons it was not tuned on. Until the site can be reached, `data/odds_seed.json` holds a hand-collected set for one round, for display only.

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
- Missing players change the win chance only when you mark them, and only in the Premier League. Injury news alone, a day early, didn't improve predictions.
- Counts run a few points low this season, as shots and cards are up across the league. The Accuracy page shows by how much.
- Total shots were left out: the numbers weren't good enough.
- La Liga table ties use goal difference, not head-to-head.

## Data credits

[openfootball](https://github.com/openfootball), [datasets/football-datasets](https://github.com/datasets/football-datasets), [vaastav/Fantasy-Premier-League](https://github.com/vaastav/Fantasy-Premier-League), [olbauday/FPL-Core-Insights](https://github.com/olbauday/FPL-Core-Insights). Font: Barlow (OFL).
