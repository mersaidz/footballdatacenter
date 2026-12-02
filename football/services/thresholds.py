"""
A club's own thresholds for the daily status. Defaults are the sports-science ones the
platform shipped with; S&C can move them within safe limits in Settings.

Speed and acceleration bands (HSR from 19.8 km/h, sprint, accelerations from 3 m/s²) are
not here: they come from the club's OpenField settings with the data itself.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, fields


@dataclass(frozen=True)
class Thresholds:
    reduce_above: float = 1.5      # ACWR above → reduce load
    hold_above: float = 1.3        # ACWR above → don't add load
    build_below: float = 0.8       # distance ACWR below → build up
    build_hsr_below: float = 0.6   # HSR ACWR below → build up
    vmax_pct: int = 90             # "near top speed" = this % of the player's own Vmax…
    vmax_days: int = 7             # …at least once in this many days
    no_session_days: int = 3       # this many days without a session → build up
    returning_days: int = 7        # after an injury ends, "returning" for this many days
    md1_minutes: int = 60          # MD+1: played this many minutes or more → recovery group, fewer → top-up
    pct_green: int = 95            # match report: ≥ this % of the player's usual match is green…
    pct_red: int = 85              # …below this is red, in between amber
    corridor: int = 10             # a training day is "in the corridor" within ± this many points of its target (% of a match)
    md_corridor: int = 15          # against the usual same day: ± this many % is "as usual"

    @property
    def vmax_share(self) -> float:
        return self.vmax_pct / 100


DEFAULT = Thresholds()

# (min, max, step) — a club can tune, not switch the safety net off.
LIMITS: dict[str, tuple[float, float, float]] = {
    'reduce_above': (1.2, 2.0, 0.05),
    'hold_above': (1.05, 1.8, 0.05),
    'build_below': (0.5, 1.0, 0.05),
    'build_hsr_below': (0.3, 1.0, 0.05),
    'vmax_pct': (80, 95, 1),
    'vmax_days': (3, 14, 1),
    'no_session_days': (2, 7, 1),
    'returning_days': (0, 21, 1),
    'md1_minutes': (30, 90, 5),
    'pct_green': (85, 100, 1),
    'pct_red': (60, 95, 1),
    'corridor': (3, 25, 1),
    'md_corridor': (5, 30, 1),
}
INTS = {f.name for f in fields(Thresholds) if f.type in ('int', int)}


class ThresholdError(ValueError):
    def __init__(self, field: str, code: str):
        super().__init__(f'{field}: {code}')
        self.field, self.code = field, code


def clean(values: dict) -> dict:
    """Only known keys, within limits, and in a sensible order. Returns what to store (overrides only)."""
    out = {}
    for key, raw in (values or {}).items():
        if key not in LIMITS or raw is None or raw == '':
            continue
        try:
            v = int(raw) if key in INTS else round(float(raw), 2)
        except (TypeError, ValueError):
            raise ThresholdError(key, 'number')
        lo, hi, _ = LIMITS[key]
        if not lo <= v <= hi:
            raise ThresholdError(key, 'range')
        if v != getattr(DEFAULT, key):
            out[key] = v
    th = Thresholds(**{**asdict(DEFAULT), **out})
    if th.hold_above >= th.reduce_above:
        raise ThresholdError('hold_above', 'below_reduce')
    if th.build_below >= th.hold_above:
        raise ThresholdError('build_below', 'below_hold')
    if th.pct_red >= th.pct_green:
        raise ThresholdError('pct_red', 'below_green')
    return out


def for_club(club) -> Thresholds:
    stored = getattr(club, 'load_settings', None) or {}
    known = {k: v for k, v in stored.items() if k in LIMITS}
    try:
        return Thresholds(**{**asdict(DEFAULT), **known})
    except TypeError:
        return DEFAULT


def as_dict(th: Thresholds) -> dict:
    return asdict(th)
