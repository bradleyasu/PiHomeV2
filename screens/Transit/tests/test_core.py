"""Headless unit tests for the Transit screen's pure-Python core.

These cover the pieces that carry real logic risk and don't need Kivy/GL:
the polyline decoder, the API budget guard, and the interpolation math.

Run directly:   python3 screens/Transit/tests/test_core.py
Or with pytest: python3 -m pytest screens/Transit/tests/test_core.py
"""

import os
import sys
import tempfile

# Allow `import screens.Transit.*` when run directly from the repo root.
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from screens.Transit import polyline
from screens.Transit.budget import BudgetGuard
from screens.Transit import interpolate


# ── polyline ──────────────────────────────────────────────────────────

def test_polyline_canonical():
    # Google's documented example.
    pts = polyline.decode("_p~iF~ps|U_ulLnnqC_mqNvxq`@")
    expected = [(38.5, -120.2), (40.7, -120.95), (43.252, -126.453)]
    assert len(pts) == 3
    for (la, lo), (ela, elo) in zip(pts, expected):
        assert abs(la - ela) < 1e-5, (la, ela)
        assert abs(lo - elo) < 1e-5, (lo, elo)


def test_polyline_empty_and_truncated():
    assert polyline.decode("") == []
    assert polyline.decode(None) == []
    # Truncated input must not raise.
    polyline.decode("_p~iF~ps|U_ulL")


# ── budget guard ──────────────────────────────────────────────────────

class _Clock:
    def __init__(self, t=1_700_000_000.0):
        self.t = t
    def __call__(self):
        return self.t


def _tmp():
    fd, path = tempfile.mkstemp(suffix=".json")
    os.close(fd)
    os.remove(path)  # start with no file
    return path


def test_budget_per_minute_limit():
    clk = _Clock()
    g = BudgetGuard(path=_tmp(), per_minute=5, per_month=1500, time_fn=clk)
    assert all(g.try_spend(1) for _ in range(5))
    assert not g.try_spend(1)          # 6th in the same minute is blocked
    assert g.seconds_until_token() > 0
    clk.t += 61                        # window slides
    assert g.seconds_until_token() == 0
    assert g.try_spend(1)


def test_budget_monthly_limit_and_persistence():
    clk = _Clock()
    path = _tmp()
    g = BudgetGuard(path=path, per_minute=1000, per_month=10, time_fn=clk)
    for i in range(10):
        clk.t += 1
        assert g.try_spend(1), i
    assert not g.try_spend(1)
    assert g.month_remaining == 0
    # A fresh guard reading the same file sees the spent monthly budget.
    g2 = BudgetGuard(path=path, per_minute=1000, per_month=10, time_fn=clk)
    assert g2.month_used == 10
    assert not g2.try_spend(1)


def test_budget_month_rollover_resets():
    clk = _Clock(t=1_700_000_000.0)  # within one month
    path = _tmp()
    g = BudgetGuard(path=path, per_minute=1000, per_month=2, time_fn=clk)
    assert g.try_spend(2)
    assert not g.try_spend(1)
    clk.t += 40 * 24 * 3600          # jump ~40 days into a new month
    assert g.month_remaining == 2
    assert g.try_spend(1)


# ── interpolation ─────────────────────────────────────────────────────

def _straight_path():
    # ~111 m per 0.001 deg latitude; a north-running line.
    return [(45.000, -73.000), (45.010, -73.000)]


def test_project_and_point_at_distance():
    pts = _straight_path()
    cum = interpolate.cumulative(pts)
    assert cum[-1] > 1000  # ~1.1 km
    # A point near the midpoint projects to ~half the path length.
    d = interpolate.project_distance(45.005, -73.0001, pts, cum)
    assert abs(d - cum[-1] / 2) < cum[-1] * 0.05
    mid = interpolate.point_at_distance(pts, cum, cum[-1] / 2)
    assert abs(mid[0] - 45.005) < 1e-4


def test_interpolator_advances_then_clamps():
    pts = _straight_path()
    vi = interpolate.VehicleInterpolator(pts)
    # Two fixes 30 s apart moving north a quarter of the way each step.
    cum = interpolate.cumulative(pts)
    quarter = interpolate.point_at_distance(pts, cum, cum[-1] * 0.25)
    half = interpolate.point_at_distance(pts, cum, cum[-1] * 0.50)
    vi.update(quarter[0], quarter[1], 1000.0)
    vi.update(half[0], half[1], 1030.0)   # speed implies ~quarter path / 30 s
    # 15 s later it should be partway between half and three-quarters, moving north.
    pos = vi.position_at(1045.0)
    assert pos[0] > half[0]
    # Far in the future it must clamp to the end of the path, not overshoot.
    end = vi.position_at(1030.0 + 10_000)
    assert abs(end[0] - pts[-1][0]) < 1e-6


def test_interpolator_without_path_holds_position():
    vi = interpolate.VehicleInterpolator([])
    vi.update(45.0, -73.0, 1000.0)
    assert vi.position_at(1100.0) == (45.0, -73.0)


def _run_all():
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
        print("ok -", fn.__name__)
    print("\nAll {} tests passed.".format(len(fns)))


if __name__ == "__main__":
    _run_all()
