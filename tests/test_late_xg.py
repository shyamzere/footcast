import numpy as np
import pandas as pd

from footcast.model import LAG, Config, fit


def test_late_data_is_not_used_before_it_was_out():
    """Expected goals that came out a month later must not change a prediction made at the time."""
    rng, clubs = np.random.default_rng(0), list("abcdef")
    d = pd.DataFrame([dict(date=pd.Timestamp("2025-08-01") + pd.Timedelta(days=i), comp="en.1", season=2025, home=clubs[i % 6], away=clubs[(i + 1 + i // 6 % 5) % 6], hg=rng.poisson(1.5), ag=rng.poisson(1.2),
                           hs=12.0, as_=10.0, hst=4.0, ast=3.0, hxg=1.4, axg=1.1, late=True) for i in range(120)])
    asof = d.date.max() + pd.Timedelta(days=1)
    wild = d.assign(hxg=np.where(d.date >= asof - pd.Timedelta(days=LAG), 9.0, d.hxg))
    a, b = (fit(x, asof, Config(goals=0.0)).rates("en.1", "a", "b") for x in (d, wild))
    assert a == b
    old = d.assign(hxg=np.where(d.date < asof - pd.Timedelta(days=LAG), 9.0, d.hxg))
    assert fit(old, asof, Config(goals=0.0)).rates("en.1", "a", "b") != a
