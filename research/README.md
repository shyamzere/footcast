# What was tested

Each factor was added on top of the finished model and scored on matches it had not seen. A positive gain in log loss that is clear of zero earns a place.

| Factor | Matches | Gain (95% range) | Verdict |
|---|---|---|---|
| Regulars missing from the starting line-up | 1,333 (PL) | +0.0046 (+0.0005 to +0.0090) | **Used** when team news is entered |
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
| Separate tuning for each competition | 3,099 | about 0 | No help |

Not tested, for want of data: weather, new managers, travel.

Two traps found on the way:
- **Substitutes leak the result.** "Did not play" made missing attackers look helpful, because losing sides bring attackers on. Use starts only.
- **Last season's injury file marks players who later left as out all year.** Drop status `u`.

`python -m research.lineups` and `python -m research.meetings` rerun the two that matter most.
