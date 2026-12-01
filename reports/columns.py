"""
The metrics a report prints are the user's metric set (the same one he picked on screen):
duration, distance, sprints, accelerations, PlayerLoad, metabolic power, RHIE… whatever the club tracks.
"""
from __future__ import annotations

from metrics.labels import metric_dict
from metrics.models import Aggregation, MetricDefinition
from metrics.services import CORE_METRICS, ensure_core_metrics, value_of

MAX_PDF = 10        # columns that still read on a page; the rest go to Excel only


def keepers_only(defs) -> bool:
    """A keepers' set (two or more goalkeeping measures: dives, dive load, jumps…) is about keepers only."""
    from metrics.models import Category
    return sum(1 for d in defs if d.category == Category.GOALKEEPING) >= 2


def default_metrics(club) -> list[MetricDefinition]:
    ensure_core_metrics(club)
    keys = [m['key'] for m in CORE_METRICS]
    defs = {d.key: d for d in MetricDefinition.objects.filter(club=club, key__in=keys)}
    return [defs[k] for k in keys if k in defs]


def columns(defs: list[MetricDefinition]) -> list[dict]:
    """Labels in the reader's language (set by the request), plus what printing needs."""
    out = []
    for d in defs:
        m = metric_dict(d)
        out.append({**m, 'def': d, 'decimals': d.decimals, 'aggregation': d.aggregation,
                    'title': m['short_label'] + (f", {m['unit']}" if m['unit'] and m['unit'].lower() not in m['short_label'].lower() else '')})
    return out


def one(load, cols) -> list:
    return [value_of(load, c['def']) for c in cols]


def combine(loads, cols) -> list:
    """A week of loads: sums add up, peaks take the max, rates are minute-weighted."""
    out = []
    for c in cols:
        vals = [(value_of(pl, c['def']), float(pl.duration_min or 0)) for pl in loads]
        vals = [(v, m) for v, m in vals if v is not None]
        if not vals:
            out.append(None)
        elif c['aggregation'] == Aggregation.MAX:
            out.append(max(v for v, _ in vals))
        elif c['aggregation'] == Aggregation.MEAN:
            mins = sum(m for _, m in vals)
            out.append(round(sum(v * m for v, m in vals) / mins, max(c['decimals'], 1)) if mins else None)
        else:
            out.append(round(sum(v for v, _ in vals), c['decimals']))
    return out
