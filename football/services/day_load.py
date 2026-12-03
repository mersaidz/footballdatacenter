"""
How hard a training day was, judged player by player and then counted for the team.

  - A day is everything recorded that day: an early rehab session, the main session, a top-up after it.
    Each player's day is the sum of his own records.
  - Each player is compared with HIS match (per 90, his matches of 45'+): a centre-back's 70% of HSR is 70%
    of a centre-back's match, so positions need no targets of their own. Fewer than 4 own matches: his line's
    match (defence / midfield / attack), then the team's.
  - Four measures against the day's target (% of a match, ±10 points): distance, HSR, sprint, acc+dec.
    A player is in the corridor when at least 3 of 4 are.
  - Not judged: keepers (their load is dives, not running), players the medical staff marked out or on modified
    training, and players OpenField tagged as individual — shown apart as "individual".
  - Match day: those who played less than the MD+1 split (60') are judged on match + top-up against the top-up target.
  - Against the same day before: the typical player (median) of this MD-3 against the last 8 MD-3s.

Every comparison needs history: 4 matches and 4 earlier days with the same code. Until then: "collecting n of 4".
"""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import date
from statistics import mean, median

from clubs.models import Player
from football.models import PlayerLoad, TrainingSession
from football.services import performance as perf

MIN_HISTORY = 4
MD_TOLERANCE = 15          # % around the usual MD-3 that is still "as usual"
# % of the match for each day: volume (distance), intensity (HSR), top speed (sprint), mechanical load (acc+dec).
# Starting values only: the usual microcycle pattern described in studies of professional teams (Martín-García 2018, Akenhead 2016,
# Anderson 2016, Kelly 2019), rounded, not copied from one table; MD-6, MD-5, MD+2 by analogy (one match a week there). The club sets its own in Settings, or takes its own medians.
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
    'MD': {'dist': 70, 'hsr': 60, 'spr': 50, 'ad': 70},        # match day: minutes played + top-up, for those under 60'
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


LINES = {'CB': 'def', 'FB': 'def', 'DM': 'mid', 'CM': 'mid', 'AM': 'mid', 'W': 'att', 'CF': 'att'}
SMALL_GROUP = 4            # a separate session with fewer players (early rehab, a top-up) never makes the team day alone


def _vals(x) -> dict:
    f = lambda v: float(v or 0)                                                  # noqa: E731
    return {'dist': f(x.total_distance_m), 'hsr': f(x.hsr_distance_m), 'spr': f(x.sprint_distance_m),
            'ad': f(x.accelerations) + f(x.decelerations), 'pl': f(x.player_load), 'min': f(x.duration_min)}


def team_day(loads, gk) -> dict | None:
    """Average outfield player who did the whole session (kept for the drills' per-minute numbers)."""
    full = [x for x in loads if x.player_id not in gk and (x.participation or 'full') == 'full'] or \
           [x for x in loads if x.player_id not in gk]
    if not full:
        return None
    vs = [_vals(x) for x in full]
    return {k: mean(v[k] for v in vs) for k in ('dist', 'hsr', 'spr', 'ad', 'pl')} | {'players': len(full)}


def _match_refs(rows, gk, players) -> tuple[dict, dict, dict, int]:
    """Per-90 match demand: each player's own (4+ matches of 45'), each line's, the team's; and how many team matches."""
    matches = [r for r in rows if r.is_match and r.minutes >= perf.MATCH_REF_MIN]
    by_player, by_line = defaultdict(list), defaultdict(list)
    line_of = {p.pk: LINES.get(p.primary_position, '') for p in players}
    for r in matches:
        if r.player_id in gk:
            continue
        by_player[r.player_id].append(r)
        if line_of.get(r.player_id):
            by_line[line_of[r.player_id]].append(r)

    def per90(rs):
        mins = sum(r.minutes for r in rs)
        if not mins:
            return None
        out = {m: sum(r.vals[m] for r in rs) / mins * 90 for m in ('dist', 'hsr', 'spr', 'acc', 'dec')}
        return {'dist': out['dist'], 'hsr': out['hsr'], 'spr': out['spr'], 'ad': out['acc'] + out['dec']}
    own = {pid: per90(rs) for pid, rs in by_player.items() if len({r.session_id for r in rs}) >= MIN_HISTORY}
    line = {ln: per90(rs) for ln, rs in by_line.items() if len({r.session_id for r in rs}) >= MIN_HISTORY}
    team = per90([r for r in matches if r.player_id not in gk])
    return own, line, team or {}, len({r.session_id for r in matches})


def _verdicts(day: dict, ref: dict, targets: dict, tol: int = TARGET_TOLERANCE) -> dict:
    out = {}
    for k in MEASURES:
        pct = round(day[k] / ref[k] * 100) if ref.get(k) else None
        t = targets.get(k)
        v = None
        if pct is not None and t:
            v = 'in' if abs(pct - t) <= tol else 'above' if pct > t else 'below'
        out[k] = {'pct': pct, 'target': t, 'verdict': v}
    return out


def _overall(measures: dict) -> str | None:
    judged = [m['verdict'] for m in measures.values() if m['verdict']]
    if not judged:
        return None
    n_in = judged.count('in')
    if n_in >= len(judged) - 1:
        return 'in'
    return 'above' if judged.count('above') > judged.count('below') else 'below' if judged.count('below') > judged.count('above') else 'mixed'


def _day_loads(team, day: date):
    """Every record of the day, per player, and which sessions they were."""
    loads = list(PlayerLoad.objects.filter(training_session__team=team, training_session__start__date=day)
                 .select_related('training_session', 'player'))
    sessions = {x.training_session_id: x.training_session for x in loads}
    size = defaultdict(set)
    for x in loads:
        size[x.training_session_id].add(x.player_id)
    return loads, sessions, size


def judge_day(team, day: date, md_code: str = '') -> dict | None:
    """The whole day of the team: every player judged against his own match, then counted."""
    from football.services.thresholds import for_club

    loads, sessions, size = _day_loads(team, day)
    if not loads:
        return None
    gk = perf.goalkeepers(team)
    is_match_day = any(s.session_type == 'match' for s in sessions.values())
    main = [s for s in sessions.values() if s.session_type != 'match' and len(size[s.pk]) > SMALL_GROUP]
    md = md_key(md_code) or md_key(next((s.md_code for s in sorted(main or sessions.values(), key=lambda s: -len(size[s.pk]))
                                         if s.md_code), ''))
    if is_match_day:
        md = 'MD'
    rows = perf.team_rows(team, end=day)
    history = [r for r in rows if r.day < day]
    players = {x.player_id: x.player for x in loads}
    own, line, team_ref, n_matches = _match_refs(history, gk, list(Player.objects.filter(club=team.club, current_team=team)))
    targets = md_targets(team.club).get(md) or {}
    out_now, _back = perf.availability_on(list(players.values()), day)
    th = for_club(team.club)
    split = th.md1_minutes

    per_player = defaultdict(lambda: defaultdict(float))
    tags = defaultdict(set)
    for x in loads:
        v = _vals(x)
        for k, val in v.items():
            per_player[x.player_id][k] += val
        tags[x.player_id].add(x.participation or 'full')
        if x.training_session.session_type == 'match':
            per_player[x.player_id]['match_min'] += v['min']

    # A small group on its own (early rehab, a late returner) with nobody from the main session: their own work, even
    # when nobody marked them injured. A top-up shares players with the main session and stays part of the day.
    main_ids = set().union(*(size[s.pk] for s in main)) if main else set()
    separate = {pid for pid in per_player if main_ids and pid not in main_ids
                and all(len(size[sid]) <= SMALL_GROUP and not size[sid] & main_ids for sid in {x.training_session_id for x in loads if x.player_id == pid})}

    judged, individual, keepers, played = [], [], [], []
    for pid, d in per_player.items():
        p = players[pid]
        row = {'player_id': pid, 'name': p.display_name, 'n': p.shirt_number, 'line': LINES.get(p.primary_position, ''),
               'minutes': round(d['min']), 'day': {k: round(d[k]) for k in ('dist', 'hsr', 'spr', 'ad')}}
        if pid in gk:
            keepers.append(row)
            continue
        ep = out_now.get(pid)
        if (ep is not None and ep.status in ('unavailable', 'modified')) or tags[pid] <= {'alternate'} or (pid in separate and not is_match_day):
            row['why'] = ep.status if ep is not None else 'alternate' if tags[pid] <= {'alternate'} else 'separate'
            individual.append(row)
            continue
        if is_match_day and d['match_min'] >= split:
            row['match_min'] = round(d['match_min'])
            played.append(row)
            continue
        ref, source = (own[pid], 'own') if pid in own else (line[row['line']], 'line') if row['line'] in line else (team_ref, 'team')
        row['source'] = source
        row['measures'] = _verdicts(d, ref, targets, th.corridor)
        row['verdict'] = _overall(row['measures'])
        judged.append(row)

    ready = n_matches >= MIN_HISTORY and bool(team_ref)
    if not ready:
        for r in judged:
            for m in r['measures'].values():
                m['verdict'] = None
            r['verdict'] = None
    summary = {}
    for k in MEASURES:
        pcts = [r['measures'][k]['pct'] for r in judged if r['measures'][k]['pct'] is not None]
        med = round(median(pcts)) if pcts else None
        v = None
        if ready and med is not None and targets.get(k):
            v = 'in' if abs(med - targets[k]) <= th.corridor else 'above' if med > targets[k] else 'below'
        summary[k] = {'pct': med, 'target': targets.get(k), 'verdict': v,
                      'in': sum(1 for r in judged if r['measures'][k]['verdict'] == 'in'),
                      'above': sum(1 for r in judged if r['measures'][k]['verdict'] == 'above'),
                      'below': sum(1 for r in judged if r['measures'][k]['verdict'] == 'below')}
    by_line = {}
    for ln in ('def', 'mid', 'att', ''):
        rs = [r for r in judged if r['line'] == ln]
        if rs:
            by_line[ln or 'other'] = {'players': len(rs), 'in': sum(1 for r in rs if r['verdict'] == 'in'),
                                      'pct': {k: round(median([r['measures'][k]['pct'] for r in rs if r['measures'][k]['pct'] is not None]))
                                              if any(r['measures'][k]['pct'] is not None for r in rs) else None for k in MEASURES}}
    n_in = sum(1 for r in judged if r['verdict'] == 'in')
    off = [r for r in judged if r['verdict'] not in (None, 'in')]
    for r in off:
        r['off'] = [k for k in MEASURES if r['measures'][k]['verdict'] in ('above', 'below')]

    # the day's load from the typical player: distance and HSR as % of a match
    both = [summary[k]['pct'] for k in ('dist', 'hsr') if summary[k]['pct'] is not None]
    pct = round(mean(both)) if both else None
    load = next(level for top, level in LOAD_BY_MATCH_PCT if pct < top) if ready and pct is not None and not is_match_day else None
    typical = {k: round(median([per_player[r['player_id']][k] for r in judged])) for k in ('dist', 'hsr', 'spr', 'ad')} if judged else None

    vs_match = {'matches': n_matches, 'need': MIN_HISTORY, 'ready': ready, 'measures': summary, 'md': md,
                'pct': summary['dist']['pct'], 'target': summary['dist']['target'],
                'players': len(judged), 'in': n_in, 'verdict': ('in' if n_in >= 0.75 * len(judged) else 'mostly_in'
                                                                  if n_in >= 0.5 * len(judged) else 'off') if ready and judged else None,
                'own_refs': sum(1 for r in judged if r.get('source') == 'own'),
                'off_players': [{'name': r['name'], 'n': r['n'], 'line': r['line'],
                                 'off': [(k, r['measures'][k]['pct'], r['measures'][k]['verdict']) for k in r['off']]} for r in off],
                'by_line': by_line}
    return {'md': md, 'match_day': is_match_day, 'team': typical, 'vs_match': vs_match, 'corridor': th.corridor, 'md_corridor': th.md_corridor,
            'vs_md': _vs_same_day(team, day, md, typical, gk, min(SMALL_GROUP + 1, len(judged)), th.md_corridor) if not is_match_day else _empty_md(md),
            'load': load, 'individual': individual, 'keepers': keepers, 'played': played,
            'sessions': [{'id': s.pk, 'name': s.name, 'players': len(size[s.pk]), 'type': s.session_type,
                          'start': s.start.isoformat()} for s in sorted(sessions.values(), key=lambda s: s.start)]}


def _empty_md(md):
    return {'md': md, 'sessions': 0, 'need': MIN_HISTORY, 'ready': False, 'usual': None, 'change': None, 'verdict': None, 'measures': {}}


def _typical_day(team, day: date, gk, min_size: int = SMALL_GROUP + 1) -> dict | None:
    """The median outfield player of an earlier day (individual work and keepers left out)."""
    loads, sessions, size = _day_loads(team, day)
    if not any(len(v) >= min_size for v in size.values()):
        return None
    tot = defaultdict(lambda: defaultdict(float))
    tags = defaultdict(set)
    for x in loads:
        if x.player_id in gk:
            continue
        tags[x.player_id].add(x.participation or 'full')
        for k, v in _vals(x).items():
            tot[x.player_id][k] += v
    ps = [pid for pid in tot if not tags[pid] <= {'alternate'}]
    if not ps:
        return None
    return {k: median([tot[pid][k] for pid in ps]) for k in ('dist', 'hsr', 'spr', 'ad')}


def _vs_same_day(team, day: date, md: str, now: dict | None, gk, min_size: int = SMALL_GROUP + 1, tol: int = MD_TOLERANCE) -> dict:
    out = _empty_md(md)
    if not md or not now:
        return out
    days = []
    seen = set()
    for s in TrainingSession.objects.filter(team=team, start__date__lt=day).exclude(session_type='match').order_by('-start'):
        d = s.start.date()
        if d in seen or md_key(s.md_code) != md:
            continue
        seen.add(d)
        t = _typical_day(team, d, gk, max(1, min_size))
        if t:
            days.append(t)
        if len(days) == 8:
            break
    out['sessions'] = len(days)
    if not days:
        return out
    usual = {k: mean(d[k] for d in days) for k in ('dist', 'hsr', 'spr', 'ad')}
    out['usual'] = {k: round(v) for k, v in usual.items()}
    out['ready'] = len(days) >= MIN_HISTORY
    for k in MEASURES:
        c = round((now[k] / usual[k] - 1) * 100) if usual[k] else None
        v = None
        if out['ready'] and c is not None:
            v = 'usual' if abs(c) <= tol else 'higher' if c > 0 else 'lower'
        out['measures'][k] = {'change': c, 'verdict': v}
    out['change'] = out['measures']['dist']['change']
    judged = [m['verdict'] for m in out['measures'].values() if m['verdict']]
    if judged:
        out['in'], out['judged'] = judged.count('usual'), len(judged)
        hi, lo = judged.count('higher'), judged.count('lower')
        out['verdict'] = 'usual' if out['in'] >= len(judged) - 1 else 'higher' if hi > lo else 'lower' if lo > hi else 'mixed'
    return out


def compare(session: TrainingSession) -> dict | None:
    """The day this session belongs to (kept for callers that start from a session)."""
    return judge_day(session.team, session.start.date(), session.md_code)


def load_verdict(planned: str, actual: str | None) -> str | None:
    if not planned or not actual:
        return None
    d = LOAD_ORDER.index(actual) - LOAD_ORDER.index(planned)
    return 'as_planned' if d == 0 else 'higher' if d > 0 else 'lower'


def suggest_targets(team, weeks: int = 8, today: date | None = None) -> dict:
    """
    What the club's own days really gave, as % of a match: for each day code with 4+ days in the last `weeks`
    weeks, the median of the typical player's % per measure. Offered as targets; S&C decides.
    """
    from datetime import timedelta
    from django.utils import timezone
    today = today or timezone.localdate()
    start = today - timedelta(weeks=weeks)
    days = sorted({s.start.date() for s in TrainingSession.objects.filter(team=team, start__date__gte=start, start__date__lte=today)
                   .exclude(session_type='match')})
    by_md = defaultdict(lambda: defaultdict(list))
    for d in days:
        j = judge_day(team, d)
        if not j or j['match_day'] or not j['md'] or not j['vs_match']['ready']:
            continue
        for k, x in j['vs_match']['measures'].items():
            if x['pct'] is not None:
                by_md[j['md']][k].append(x['pct'])
        by_md[j['md']]['_days'].append(1)
    out = {}
    for md, vals in by_md.items():
        n = len(vals['_days'])
        if n >= MIN_HISTORY:
            out[md] = {k: round(median(vals[k])) for k in MEASURES if vals.get(k)} | {'days': n}
    return {'from': start.isoformat(), 'to': today.isoformat(), 'weeks': weeks, 'targets': out, 'need': MIN_HISTORY}
