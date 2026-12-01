"""
How hard a training day was, judged twice:

  1. against the match: the team's distance as % of its match demand per 90, and whether it stayed in the
     club's corridor for that day (MD-3 ≈ 70% of a match, ±10 points — targets in Settings);
  2. against the same day before: this MD-3 against the club's earlier MD-3s.

Both need history to mean anything: at least 4 matches of 45'+ for the match demand and 4 earlier sessions
with the same code. Until then the numbers are shown as "collecting: 2 of 4", without a verdict.
"""
from __future__ import annotations

import re
from statistics import mean

from football.models import PlayerLoad, TrainingSession
from football.services import performance as perf

MIN_HISTORY = 4
MD_TOLERANCE = 15          # % around the usual MD-3 that is still "as usual"
# % of the match for each day: volume (distance), intensity (HSR), top speed (sprint), mechanical load (acc+dec).
# Indicative values from microcycle studies of professional teams; the club sets its own in Settings.
MEASURES = ('dist', 'hsr', 'spr', 'ad')
DEFAULT_MD_TARGETS = {
    'MD+1': {'dist': 30, 'hsr': 20, 'spr': 15, 'ad': 30},      # compensatory for those who did not play
    'MD+2': {'dist': 55, 'hsr': 40, 'spr': 30, 'ad': 60},
    'MD-6': {'dist': 55, 'hsr': 40, 'spr': 30, 'ad': 60},
    'MD-5': {'dist': 60, 'hsr': 45, 'spr': 35, 'ad': 75},
    'MD-4': {'dist': 60, 'hsr': 40, 'spr': 30, 'ad': 90},      # strength: small pitches, many accelerations
    'MD-3': {'dist': 75, 'hsr': 70, 'spr': 50, 'ad': 70},      # endurance: big pitches, close to a match
    'MD-2': {'dist': 50, 'hsr': 35, 'spr': 25, 'ad': 50},
    'MD-1': {'dist': 40, 'hsr': 20, 'spr': 25, 'ad': 35},      # activation: little volume, short sprints
}
TARGET_TOLERANCE = 10      # percentage points around the target that are "in the corridor"
# the day's load from its share of a match, distance and HSR averaged (compared with the load written in the plan)
LOAD_BY_MATCH_PCT = [(25, 'recovery'), (40, 'low'), (55, 'medium'), (75, 'high'), (999, 'max')]
LOAD_ORDER = ['recovery', 'low', 'medium', 'high', 'max']


def md_key(code: str) -> str:
    """'MD+1/-2' → 'MD+1', 'md-3' → 'MD-3'."""
    m = re.match(r'(?i)\s*(md\s*[+-]?\s*\d*)', code or '')
    return re.sub(r'\s', '', m.group(1)).upper() if m else ''


def md_targets(club) -> dict[str, dict[str, int]]:
    stored = (getattr(club, 'load_settings', None) or {}).get('md_targets') or {}
    out = {k: dict(v) for k, v in DEFAULT_MD_TARGETS.items()}
    for md, v in stored.items():
        if isinstance(v, (int, float)):                        # older settings: one number, the distance
            v = {'dist': v}
        out.setdefault(md, {}).update({k: int(x) for k, x in v.items() if k in MEASURES and x not in (None, '')})
    return out


def team_day(loads, gk) -> dict | None:
    """Average outfield player who did the whole session."""
    full = [x for x in loads if x.player_id not in gk and (x.participation or 'full') == 'full'] or \
           [x for x in loads if x.player_id not in gk]
    if not full:
        return None
    f = lambda v: float(v or 0)                                                  # noqa: E731
    return {'dist': mean(f(x.total_distance_m) for x in full), 'hsr': mean(f(x.hsr_distance_m) for x in full),
            'spr': mean(f(x.sprint_distance_m) for x in full),
            'ad': mean(f(x.accelerations) + f(x.decelerations) for x in full), 'pl': mean(f(x.player_load) for x in full),
            'players': len(full)}


def compare(session: TrainingSession) -> dict | None:
    team = session.team
    gk = perf.goalkeepers(team)
    now = team_day(list(PlayerLoad.objects.filter(training_session=session)), gk)
    if now is None:
        return None
    day = session.start.date()
    md = md_key(session.md_code)

    # 1. against the match, measure by measure
    rows = perf.team_rows(team, end=day)
    matches = {r.session_id for r in rows if r.is_match and r.minutes >= perf.MATCH_REF_MIN and r.day < day}
    ref = perf.match_reference([r for r in rows if r.day < day], None, gk)
    ref = {'dist': ref.get('dist'), 'hsr': ref.get('hsr'), 'spr': ref.get('spr'),
           'ad': (ref.get('acc') or 0) + (ref.get('dec') or 0) or None} if ref else {}
    targets = md_targets(team.club).get(md) or {}
    ready = len(matches) >= MIN_HISTORY and bool(ref.get('dist'))
    per = {}
    for k in MEASURES:
        pct = round(now[k] / ref[k] * 100) if ref.get(k) else None
        t = targets.get(k)
        v = None
        if ready and pct is not None and t:
            v = 'in' if abs(pct - t) <= TARGET_TOLERANCE else 'above' if pct > t else 'below'
        per[k] = {'pct': pct, 'target': t, 'verdict': v}
    judged = [k for k in MEASURES if per[k]['verdict']]
    n_in = sum(1 for k in judged if per[k]['verdict'] == 'in')
    overall = None
    if judged:
        above = sum(1 for k in judged if per[k]['verdict'] == 'above')
        below = sum(1 for k in judged if per[k]['verdict'] == 'below')
        overall = 'in' if n_in == len(judged) else 'mostly_in' if n_in >= len(judged) - 1 else 'above' if above > below \
            else 'below' if below > above else 'mixed'
    vs_match = {'matches': len(matches), 'need': MIN_HISTORY, 'ready': ready, 'measures': per,
                'pct': per['dist']['pct'], 'target': per['dist']['target'],          # the distance, for short views
                'in': n_in, 'judged': len(judged), 'verdict': overall,
                'off': [k for k in judged if per[k]['verdict'] != 'in']}

    # 2. against the same day before
    vs_md = {'md': md, 'sessions': 0, 'need': MIN_HISTORY, 'ready': False, 'usual': None, 'change': None, 'verdict': None,
             'measures': {}}
    if md and session.session_type != 'match':
        earlier = (TrainingSession.objects.filter(team=team, start__lt=session.start).exclude(session_type='match')
                   .order_by('-start'))
        days = []
        for s in earlier:
            if md_key(s.md_code) != md:
                continue
            d = team_day(list(PlayerLoad.objects.filter(training_session=s)), gk)
            if d and d['players'] >= min(5, now['players']):         # not a 2-player rehab session
                days.append(d)
            if len(days) == 8:                                  # the last 8 MD-3s are "the usual MD-3"
                break
        vs_md['sessions'] = len(days)
        if days:
            usual = {k: mean(d[k] for d in days) for k in ('dist', 'hsr', 'spr', 'ad', 'pl')}
            vs_md['usual'] = {k: round(v) for k, v in usual.items()}
            vs_md['ready'] = len(days) >= MIN_HISTORY
            for k in MEASURES:
                c = round((now[k] / usual[k] - 1) * 100) if usual[k] else None
                v = None
                if vs_md['ready'] and c is not None:
                    v = 'usual' if abs(c) <= MD_TOLERANCE else 'higher' if c > 0 else 'lower'
                vs_md['measures'][k] = {'change': c, 'verdict': v}
            vs_md['change'] = vs_md['measures']['dist']['change']
            vs_md['hsr_change'] = vs_md['measures']['hsr']['change']
            judged_md = [m for m in vs_md['measures'].values() if m['verdict']]
            if judged_md:
                n_usual = sum(1 for m in judged_md if m['verdict'] == 'usual')
                hi = sum(1 for m in judged_md if m['verdict'] == 'higher')
                lo = sum(1 for m in judged_md if m['verdict'] == 'lower')
                vs_md['in'], vs_md['judged'] = n_usual, len(judged_md)
                vs_md['verdict'] = 'usual' if n_usual >= len(judged_md) - 1 else 'higher' if hi > lo else 'lower' if lo > hi else 'mixed'

    # the day's load: volume and intensity together (distance and HSR as % of a match)
    both = [per[k]['pct'] for k in ('dist', 'hsr') if per[k]['pct'] is not None]
    pct = round(mean(both)) if both else None
    load = next(level for top, level in LOAD_BY_MATCH_PCT if pct < top) if vs_match['ready'] and pct is not None else None
    return {'team': {k: round(v) for k, v in now.items()}, 'vs_match': vs_match, 'vs_md': vs_md, 'load': load}


def load_verdict(planned: str, actual: str | None) -> str | None:
    if not planned or not actual:
        return None
    d = LOAD_ORDER.index(actual) - LOAD_ORDER.index(planned)
    return 'as_planned' if d == 0 else 'higher' if d > 0 else 'lower'
