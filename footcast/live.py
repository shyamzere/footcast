"""Chances while a match is being played: the goals so far, plus the goals still to come.

The page does these sums itself in site/math.js, because it is the one watching the score. This copy is what
research/live.py marks against past half-time scores, and tests/test_site.py checks that the two agree.
"""
import math

import numpy as np

from .model import matrix, summary

SHARE = 0.45  # of all goals come before half-time
LATE = 4.0  # minutes' worth of goals still to come when the clock shows 90
LEAD, CHASE = 0.85, 1.09  # scoring by a side that is ahead, and by one that is behind (measured before 2024-25)
RED, AGAINST = 0.67, 1.25  # scoring by a side a player down, and by its opponent (from published studies, not our data)
PARAMS = dict(share=SHARE, late=LATE, lead=LEAD, chase=CHASE, red=RED, against=AGAINST)


def left(minute, added=0, half_time=False):
    """The share of a match's goals still to come. Scoring speeds up steadily from first minute to last."""
    if half_time:
        return 1 - SHARE
    t = min(max(minute, 0), 90) / 90
    a, b = 4 * SHARE - 1, 4 - 8 * SHARE  # a straight line whose halves add up to SHARE and 1 - SHARE
    end = (a + b) * LATE / 90
    return (1 - a * t - b * t * t / 2) * (1 - end) + end * (math.exp(-added / LATE) if t == 1 else 1)


def live(x, rho, score, minute, added=0, half_time=False, reds=(0, 0)):
    """Chance of every final score. x = [home goals, away goals, home win chance, draw chance] from before kick-off."""
    r, gap = left(minute, added, half_time), score[0] - score[1]
    lh, la = x[0] * r, x[1] * r
    lh *= RED ** min(reds[0], 3) * AGAINST ** min(reds[1], 3) * (LEAD if gap > 0 else CHASE if gap < 0 else 1)
    la *= RED ** min(reds[1], 3) * AGAINST ** min(reds[0], 3) * (LEAD if gap < 0 else CHASE if gap > 0 else 1)
    M = matrix(lh, la, rho)
    F = np.zeros((M.shape[0] + score[0], M.shape[1] + score[1]))
    F[score[0]:, score[1]:] = M
    # what the learning models know beyond the two goal counts, fading as the match runs out
    B, i, j = summary(matrix(x[0], x[1], rho)), *np.indices(F.shape)
    F *= np.select([i > j, i == j], [(x[2] / B["home"]) ** r, (x[3] / B["draw"]) ** r], ((1 - x[2] - x[3]) / B["away"]) ** r)
    return F / F.sum()


def facts(F):
    i, j = np.indices(F.shape)
    return dict(home=float(F[i > j].sum()), draw=float(F[i == j].sum()), away=float(F[i < j].sum()))
