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
DEFAULT_MD_TARGETS = {'MD+1': 30, 'MD+2': 55, 'MD-6': 55, 'MD-5': 60, 'MD-4': 65, 'MD-3': 70, 'MD-2': 50, 'MD-1': 40}
TARGET_TOLERANCE = 10      # percentage points around the target that are "in the corridor"
# the day's load from its share of a match (used to compare with the load written in the plan)
LOAD_BY_MATCH_PCT = [(30, 'recovery'), (45, 'low'), (62, 'medium'), (80, 'high'), (999, 'max')]
LOAD_ORDER = ['recovery', 'low', 'medium', 'high', 'max']


def md_key(code: str) -> str:
    """'MD+1/-2' → 'MD+1', 'md-3' → 'MD-3'."""
    m = re.match(r'(?i)\s*(md\s*[+-]?\s*\d*)', code or '')
    return re.sub(r'\s', '', m.group(1)).upper() if m else ''


def md_targets(club) -> dict[str, int]:
    stored = (getattr(club, 'load_settings', None) or {}).get('md_targets') or {}
    return {**DEFAULT_MD_TARGETS, **{k: int(v) for k, v in stored.items()}}


def team_day(loads, gk) -> dict | None:
    """Average outfield player who did the whole session."""
    full = [x for x in loads if x.player_id not in gk and (x.participation or 'full') == 'full'] or \
           [x for x in loads if x.player_id not in gk]
    if not full:
        return None
    f = lambda v: float(v or 0)                                                  # noqa: E731
    return {'dist': mean(f(x.total_distance_m) for x in full), 'hsr': mean(f(x.hsr_distance_m) for x in full),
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

    # 1. against the match
    rows = perf.team_rows(team, end=day)
    matches = {r.session_id for r in rows if r.is_match and r.minutes >= perf.MATCH_REF_MIN and r.day < day}
    ref = perf.match_reference([r for r in rows if r.day < day], None, gk)
    target = md_targets(team.club).get(md)
    pct = round(now['dist'] / ref['dist'] * 100) if ref.get('dist') else None
    vs_match = {'matches': len(matches), 'need': MIN_HISTORY, 'ready': len(matches) >= MIN_HISTORY and pct is not None,
                'pct': pct, 'hsr_pct': round(now['hsr'] / ref['hsr'] * 100) if ref.get('hsr') else None,
                'match_dist': round(ref['dist']) if ref.get('dist') else None, 'target': target, 'verdict': None}
    if vs_match['ready'] and target:
        vs_match['verdict'] = 'in' if abs(pct - target) <= TARGET_TOLERANCE else 'above' if pct > target else 'below'

    # 2. against the same day before
    vs_md = {'md': md, 'sessions': 0, 'need': MIN_HISTORY, 'ready': False, 'usual': None, 'change': None, 'verdict': None}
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
            usual = {k: mean(d[k] for d in days) for k in ('dist', 'hsr', 'ad', 'pl')}
            vs_md['usual'] = {k: round(v) for k, v in usual.items()}
            vs_md['change'] = round((now['dist'] / usual['dist'] - 1) * 100) if usual['dist'] else None
            vs_md['hsr_change'] = round((now['hsr'] / usual['hsr'] - 1) * 100) if usual['hsr'] else None
        if len(days) >= MIN_HISTORY and vs_md['change'] is not None:
            vs_md['ready'] = True
            c = vs_md['change']
            vs_md['verdict'] = 'usual' if abs(c) <= MD_TOLERANCE else 'higher' if c > 0 else 'lower'

    load = next(level for top, level in LOAD_BY_MATCH_PCT if pct < top) if vs_match['ready'] else None
    return {'team': {k: round(v) for k, v in now.items()}, 'vs_match': vs_match, 'vs_md': vs_md, 'load': load}


def load_verdict(planned: str, actual: str | None) -> str | None:
    if not planned or not actual:
        return None
    d = LOAD_ORDER.index(actual) - LOAD_ORDER.index(planned)
    return 'as_planned' if d == 0 else 'higher' if d > 0 else 'lower'
