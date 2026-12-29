# Footcast

Predicts Premier League, La Liga and Champions League matches: win/draw/loss, every scoreline, goals, Premier League goalscorers, and where the season is heading.

## How it works

1. **Data** (`footcast/data.py`): 27,000+ matches since 2018 from nine leagues, two second divisions included, plus the Champions League. Shots, shots on target and expected goals (xG) where they exist.
2. **Goals model** (`footcast/model.py`): a Dixon-Coles model gives every club an attack and defence strength. It is fitted four ways: on goals or on chance quality, with a long or short memory.
3. **Learning layer** (`footcast/learn.py`): a Poisson regression and gradient-boosted trees learn how to combine those four views with Elo, form and rest days.
4. **Site** (`site/`): plain HTML, CSS and JavaScript reading one `data.json`. No server.

## How good is it

Tested on 2,244 matches from August 2024 to 27 December 2026. Each was predicted only from what was known before that week, and none was used to choose the model.

| Method | Right result | Log loss (lower is better) |
|---|---|---|
| **Footcast** | **53.4%** | **0.979** |
| Goals model alone | 52.6% | 0.980 |
| Elo ratings | 52.6% | 0.985 |
| Same guess every match | 44.9% | 1.066 |

When it was at least 70% sure (244 matches), it was right 82% of the time. The lead over the goals model alone is small enough to be luck (95% interval for the log loss gain: -0.003 to +0.004).

It has not been compared with bookmakers yet. `footcast/odds.py` does that on the same matches, and runs with every update wherever football-data.co.uk can be reached.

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
- Goalscorers are Premier League only.
- No injuries or line-ups in the match model. Injuries do count in the goalscorer chances.
- La Liga table ties use goal difference, not head-to-head.

## Data credits

[openfootball](https://github.com/openfootball), [datasets/football-datasets](https://github.com/datasets/football-datasets), [vaastav/Fantasy-Premier-League](https://github.com/vaastav/Fantasy-Premier-League), [olbauday/FPL-Core-Insights](https://github.com/olbauday/FPL-Core-Insights). Font: Barlow (OFL).
