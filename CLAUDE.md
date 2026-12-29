# Footcast

Football match predictor. Python trains the model and writes `site/data.json`; the site is static.

## Commands
- `python -m footcast.export`: full run (data, training, held-out test, site data)
- `python -m pytest -q`: tests, run before every commit
- `python -m http.server -d site 8000`: view the site

## Rules
- **No peeking.** Any feature must use only matches before the one being predicted. Seasons from 2024-25 are the final exam: choose settings on 2022-23 and 2023-24 only (`Learner`, `RHO`, `VIEWS`).
- A change to the model is only an improvement if log loss on the validation seasons drops. Hit rate alone is too noisy.
- `matrix()` exists in both `footcast/model.py` and `site/app.js`. Change both together; `tests/test_site.py` checks they agree.
- New club spelling? Add it to `ALIASES` in `footcast/names.py`.
- Never edit `data/ledger.json` by hand.

## Security
- Site: textContent only, no inline scripts or styles, no third-party requests. Keep the Content-Security-Policy strict.
- No secrets are needed anywhere. If one ever is, use GitHub Actions secrets, never the repo.
- Pin actions to a commit hash and packages to an exact version.

## Next ideas, in order of likely payoff
1. Read the bookmaker comparison after the first deploy. That number says how far there is to go.
2. Line-ups and injuries in the match model.
3. xG for La Liga and the Champions League.
