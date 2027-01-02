# Footcast

Football and UFC predictor. Python trains the model and writes `site/data.json`; the site is static.

## Commands
- `python -m footcast.export`: full run (data, training, held-out test, site data)
- `python -m footcast.fights`: the same for UFC (`site/ufc.json`)
- `python -m pytest -q`: tests, run before every commit
- `python -m http.server -d site 8000`: view the site

## Rules
- **No peeking.** Any feature must use only matches before the one being predicted. Seasons from 2024-25 are the final exam: choose settings on 2021-22 to 2023-24 only (`Learner`, `RHO`, `VIEWS`).
- A change to the model is only an improvement if log loss on the validation seasons drops. Hit rate alone is too noisy.
- `site/math.js` repeats the sums in `footcast/model.py` and `footcast/props.py`. Change both together; `tests/test_site.py` checks they agree.
- New club spelling? Add it to `ALIASES` in `footcast/names.py`.
- Never edit `data/ledger.json` by hand.
- Player files change shape between seasons (2026-27 leaves zeros blank and puts all tackles in `tackles_won`). Compare season averages before trusting a new column.
- The question box in `site/app.js` must never answer a different question from the one asked. If it can't tell, say so.

- Before adding a factor, test it the way `research/` does and add a row to the table there, even if it fails.
- Line-ups are read by the page (`getSheets` in `site/app.js`, name matching in `site/math.js`), because GitHub runs frequent schedules only a couple of times a day. Never guess: fewer than 7 recognised regulars on a side means no change. The ledger holds the prediction without line-ups.
- The open xG data comes out 30 days late. Rows marked `late` must stay hidden from any prediction made within `LAG` days of the match.
- For line-ups use who started, never who played: substitutes leak the result.

- Predictions are always Footcast's own. Betting odds are shown beside them and must never change them (the owner's choice, December 2026, knowing the bookmakers score better).
- Never word an odds move as an accusation of match-fixing.
- The app opens on the list of matches; one match is one page. Simple mode there shows the verdict, three reasons and the key numbers, nothing more.
- Live chances (`footcast/live.py`, copied in `site/math.js`) never touch the ledger or the Accuracy page: those are for predictions made before kick-off. If the live feed fails, the page must fall back to the earlier prediction.
- Shirts are plain colours. Do not add club badges.
- Anything the reader taps to open another page goes through `visit()` in `site/app.js`, so Back returns to the same page, scroll position and choices. Never call `go()` straight from a tap.
- Light and dark follow the device until someone taps the switch. `site/theme.js` runs before the page draws, so keep it tiny. Check every screen in both.
- Simple mode shows two accuracy numbers only: result right, exact score right. Keep it that way.

## UFC
- `footcast/ufc.py` is the model, `footcast/fights.py` the cards, ledger and site file, `site/ufc.js` the pages and the same sums in the browser. `tests/test_ufc.py` checks they agree.
- Fights from 2025 on are the exam. Settings were chosen on 2021 to 2024.
- The source lists winners first in old events. Every model must give exactly the opposite answer when the corners swap.
- Records from outside the UFC are only available as they stand today, so they can't be tested fairly. Leave them out.
- A new sport gets the same treatment: its own model, exam, ledger, JSON file and pages.

## Security
- Site: textContent only, no inline scripts or styles, no third-party requests except the live scores from site.api.espn.com, sent without cookies or referrer and only while a match is on. Keep the Content-Security-Policy strict.
- No secrets are needed anywhere. If one ever is, use GitHub Actions secrets, never the repo.
- Pin actions to a commit hash and packages to an exact version.

## Next ideas, in order of likely payoff
1. Close the gap to the bookmakers.
2. UFC odds to compare with, once there is a free source.
