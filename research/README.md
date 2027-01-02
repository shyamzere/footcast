# What was tested

Each factor was added on top of the finished model and scored on matches it had not seen. A positive gain in log loss that is clear of zero earns a place.

| Factor | Matches | Gain (95% range) | Verdict |
|---|---|---|---|
| Regulars missing from the starting line-up | 1,333 (PL) | +0.0046 (+0.0005 to +0.0090) | **Used** when team news is entered |
| Who usually wins the corner count | 15,097 (all leagues) | +0.0019 (+0.0010 to +0.0028) | **Used** |
| Injury news a day ahead | 420 (PL) | -0.0030 (-0.0093 to +0.0032) | Not proven |
| Result last time they met | 10,632 | -0.0001 (-0.0003 to +0.0001) | No help |
| Heavy defeat last time | 2,385 | -0.0020 (-0.0031 to -0.0008) | Hurts |
| Lost to them earlier this season | 5,620 | -0.0002 (-0.0006 to +0.0003) | No help |
| Bogey team (unbeaten in the last 5 or 6) | 2,720 | +0.0004 (-0.0003 to +0.0010) | Not proven |
| Last three meetings at this ground | 8,164 | -0.0002 (-0.0004 to +0.0001) | No help |
| Referee's home record | 2,240 (PL) | -0.0002 (-0.0008 to +0.0004) | No help |
| Newly promoted club | 2,653 | -0.0003 (-0.0007 to +0.0002) | No help |
| Nothing left to play for | 397 | -0.0085 (-0.0266 to +0.0091) | Not proven |
| Winter, weekend, start or end of season | 10,751 | about 0 | No help |
| Squad value | 860 (PL) | -0.0021 (-0.0045 to +0.0004) | No help |
| Five models with history from 2006, against two from 2013 | 15,097 (all leagues) | +0.0013 (+0.0005 to +0.0021) | **Used** |
| Rating every player by results with him on the pitch | 1,900 (PL) | +0.0008 (-0.0008 to +0.0023) | Not proven |
| Fantasy managers' transfers before the deadline | 2,962 (PL) | +0.0007 (-0.0010 to +0.0024) | Not proven, worth another look |
| Refreshing ratings daily instead of weekly | 9,535 (all leagues) | about 0 | No help |
| Three more rating views (faster, slower, mixed) | 11,459 (all leagues) | +0.0003 (-0.0001 to +0.0006) | Not proven |
| Judging missing players by performance rating, not price | 770 (PL) | -0.0002 against price, 393 right either way | No help |
| Pi-ratings | 3,525 | -0.0013 (-0.0024 to -0.0001) | Hurts |
| Half-time scores | 15,097 (all leagues) | -0.0001 (-0.0004 to +0.0002) | No help |
| Playing down red-card matches | 15,097 (all leagues) | +0.0004 (-0.0002 to +0.0011) | Not proven |
| Expected goals for all big leagues and the Champions League since 2022, as available 30 days late | 2,255 | +0.0023 (+0.0007 to +0.0039), 1,195 to 1,207 right | **Used** |
| Separate tuning for each competition | 3,099 | about 0 | No help |

## Live chances

`python -m research.live` marks the in-play sums at half-time, the one moment inside a match where we know thousands of past scores. On 1,852 Premier League and La Liga matches since August 2024 they got 60.6% of results right, against 51.7% before kick-off (log loss 0.840 against 0.988).

Plain goal counting was too sure of teams in front, in every season. Scaling a leading side's scoring to 0.85 and a trailing side's to 1.09, chosen on 2019-20 to 2023-24 only, took log loss from 0.848 to 0.840. Leads are still slightly overrated: 75% came true 69% of the time.

Other minutes, added time and red cards are not tested on our data. The red card numbers (0.67 and 1.25) follow published studies.

Not tested, for want of data: weather, travel.

Betting odds were tested on 1,862 matches: bookmakers 53.1% right, Footcast 51.8%. The best mix was all bookmakers, so they are shown for comparison and left out of the prediction.

From published work:
- **Bookmakers** get about 52% to 55% of results right, and models rarely beat them. Models given the odds match the market but don't improve on it ([2026 study](https://doi.org/10.3390/computation14090195), [2022 study](https://arxiv.org/pdf/2211.15734)).
- **New managers**: on average, no effect. The bounce is luck evening out ([Besters, van Ours and van Tuijl](https://link.springer.com/article/10.1007/s10645-016-9277-0), [van Ours](https://www.eur.nl/en/news/irrational-managerial-changes-remain-norm-europes-top-football-leagues)).
- **Match-fixing**: Sportradar flagged 0.31% of the football matches it monitored in 2025 ([summary](https://europeangaming.eu/portal/match-fixing/)). In 2024, 58% of Starlizard's suspicious matches were in leagues below the top divisions ([report](https://www.starlizardintegrity.com/wp-content/uploads/2025/03/Starlizard-Integrity-Services-2024-Football-Integrity-Report.pdf)). It can't be predicted match by match, so the site only warns when odds move a lot, and accuses nobody.

The seasons from 2024-25 have now been looked at several times. Each extra look makes a lucky result more likely, so the next honest test is new matches: `data/ledger.json`, or past odds.

Two traps found on the way:
- **Substitutes leak the result.** "Did not play" made missing attackers look helpful, because losing sides bring attackers on. Use starts only.
- **Last season's injury file marks players who later left as out all year.** Drop status `u`.

`python -m research.lineups` and `python -m research.meetings` rerun the two that matter most.
