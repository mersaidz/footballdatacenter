"""Plans against what OpenField measured; the season counted; the club's drill library."""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import date, timedelta
from difflib import SequenceMatcher
from statistics import mean

from django.db import transaction
from django.utils.translation import get_language

from football.models import ActivityPeriod, PeriodLoad, PlayerLoad
from football.services import performance as perf

from . import parse as P
from .models import PlanBlock, TrainingPlan

LOAD_ORDER = ['recovery', 'low', 'medium', 'high', 'max']
# team distance of the day against the team's usual training day (28 days): which load it really was
LOAD_BANDS = [(0.55, 'recovery'), (0.8, 'low'), (1.1, 'medium'), (1.35, 'high'), (99, 'max')]
SKIP_PERIOD_ROLES = ('segment', 'rehab', 'first_half', 'second_half', 'extra_time_1', 'extra_time_2', 'penalties')


@transaction.atomic
def save_blocks(plan: TrainingPlan) -> list[PlanBlock]:
    """The text is the truth; blocks are re-read from it on every save."""
    plan.blocks.all().delete()
    out = []
    for i, b in enumerate(P.parse(plan.text)):
        out.append(PlanBlock(club=plan.club, plan=plan, order=i, part=b.part, text=b.text[:2000], title=b.title[:150],
                             kind=b.kind, fmt=b.fmt[:30], area=b.area[:40], series=b.series, rep_min=b.rep_min,
                             rest_min=b.rest_min, minutes=b.minutes, hr_max=b.hr_max))
    PlanBlock.objects.bulk_create(out)
    return out


def block_dict(b) -> dict:
    f = lambda v: float(v) if v is not None else None                          # noqa: E731
    return {'part': b.part, 'text': b.text, 'title': b.title, 'kind': b.kind, 'fmt': b.fmt, 'area': b.area,
            'series': b.series, 'rep_min': f(b.rep_min), 'rest_min': f(b.rest_min), 'minutes': f(b.minutes), 'hr_max': b.hr_max}


def planned_minutes(blocks) -> float | None:
    mins = [float(b.minutes) for b in blocks if b.minutes and b.part != 'gym']
    return round(sum(mins)) if mins else None


# ---------- plan against fact ----------

def _v(x) -> dict:
    f = lambda v: float(v or 0)                                                  # noqa: E731
    return {'dist': f(x.total_distance_m), 'hsr': f(x.hsr_distance_m), 'ad': f(x.accelerations) + f(x.decelerations),
            'pl': f(x.player_load), 'min': f(x.duration_min)}


def _team_avg(loads, gk) -> dict | None:
    full = [x for x in loads if x.player_id not in gk and (getattr(x, 'participation', '') or 'full') == 'full'] or \
           [x for x in loads if x.player_id not in gk]
    if not full:
        return None
    vs = [_v(x) for x in full]
    return {k: mean(v[k] for v in vs) for k in ('dist', 'hsr', 'ad', 'pl', 'min')} | {'players': len(full)}


def _usual_training(team, day: date, gk) -> float | None:
    """The team's usual training-day distance over the 4 weeks before (sessions with 5+ players)."""
    days = defaultdict(list)
    for x in PlayerLoad.objects.filter(training_session__team=team, training_session__start__date__lt=day,
                                       training_session__start__date__gte=day - timedelta(28)) \
            .exclude(training_session__session_type='match').select_related('training_session'):
        days[x.training_session_id].append(x)
    avgs = [a['dist'] for a in (_team_avg(v, gk) for v in days.values() if len(v) >= 5) if a]
    return mean(avgs) if avgs else None


def actual_load(ratio: float | None) -> str | None:
    if ratio is None:
        return None
    return next(level for top, level in LOAD_BANDS if ratio < top)


_SYN = [('рондо', 'rondo'), ('квадрат', 'rondo'), ('разминк', 'warm'), ('заминк', 'cool'), ('удар', 'shoot'), ('завершен', 'finish'),
        ('стандарт', 'set'), ('игра', 'game'), ('футбол', 'game'), ('владен', 'possess'), ('спринт', 'sprint'), ('бег', 'run'),
        ('добор', 'top up'), ('атак', 'attack'), ('оборон', 'defen'), ('передач', 'pass'), ('пас', 'pass'), ('кругов', 'circuit'),
        ('техник', 'techni'), ('ускорени', 'accel'), ('вам', 'vam'), ('построени', 'buildup'), ('реакци', 'reaction'),
        ('линиям', 'sector'), ('по линиям', 'sector')]

# what a recorded piece is, from its English name in OpenField; plan blocks have their kind from the text
PERIOD_KINDS = [('set_pieces', r'set ?piece|corner|free ?kick'), ('rondo', r'rondo'), ('warm_up', r'warm'),
                ('cooldown', r'cool'), ('top_up', r'top ?up'), ('running', r'\brun|vam|jog|aerobic'),
                ('speed', r'sprint|acc?el|speed'), ('game', r'game|ssg|match|\d+ ?v ?\d+'), ('tactical', r'build|offens|defens|press|tactic|sector')]
# kinds that can stand for one another (a plan's "игра" is OpenField's "Tactical_Game"; a warm-up may be a run)
FAMILIES = [{'game', 'tactical', 'possession', 'duels', 'rondo'}, {'running', 'warm_up', 'activation', 'cooldown', 'stretching', 'top_up'},
            {'speed', 'running', 'warm_up', 'activation'}, {'set_pieces', 'shooting'}, {'technique', 'rondo', 'warm_up', 'game'}]
BETWEEN = re.compile(r'(?i)^\s*(между сериями|в паузах|в паузе|между играми)')


def _norm(name: str) -> str:
    t = (name or '').lower().replace('х', 'x').replace('_', ' ')
    t = re.sub(r'(\d)\s*v\s*(\d)', r'\1x\2', t)
    for ru, en in _SYN:
        t = t.replace(ru, en)
    return re.sub(r'\s+', ' ', re.sub(r'[^a-zа-яё0-9x+ ]', ' ', t)).strip()


def period_kind(period) -> str:
    name = (period.name or '').lower().replace('_', ' ')
    return next((k for k, rx in PERIOD_KINDS if re.search(rx, name)), '')


def _kinds_agree(block_kind: str, pkind: str) -> bool | None:
    if not block_kind or not pkind:
        return None
    if block_kind == pkind:
        return True
    return any(block_kind in f and pkind in f for f in FAMILIES)


def _similar(block, period) -> float:
    a, b = _norm(f'{block.title} {block.fmt}'), _norm(period.name)
    score = SequenceMatcher(None, a, b).ratio()
    fmt = re.sub(r'[^0-9x+]', '', _norm(block.fmt))
    if fmt and fmt.split('+')[0] in re.sub(r'\s', '', b):
        score += 0.4
    agree = _kinds_agree(block.kind, period_kind(period))
    if agree is True:
        score += 0.25
    elif agree is False:
        score -= 0.5                                  # «заминка» is never «Game_10v10»
    return max(min(score, 1.0), -0.5)


GENERIC_NAME = re.compile(r'(?i)^\s*(?:period|drill|activity|split|part|session|block|период|упражнение|часть)?\s*[#№]?\s*\d*\s*$')


def _named(period) -> bool:
    """Clubs that only cut the session into pieces leave names empty or "Period 3": then the name says nothing."""
    return bool(period.name) and not GENERIC_NAME.match(period.name)


def _mins(p) -> float:
    return (p.end - p.start).total_seconds() / 60


def _same_drill(first, nxt, rep) -> bool:
    if _named(first) and _named(nxt):
        return _norm(nxt.name) == _norm(first.name)
    rep = float(rep) if rep else _mins(first)
    return abs(_mins(nxt) - rep) <= max(3, 0.35 * rep)


def match_blocks(blocks, periods) -> dict[int, list[ActivityPeriod]]:
    """
    Plan blocks to recorded pieces of the session, keeping the order. What decides:
      - the name, when the club names its drills in OpenField (rondo ~ "Rondo 5v2", 8х8 ~ "SSG 8v8"),
        and that the kind of work agrees (a cool-down is never a game);
      - when it fits the plan: the block's start (planned minutes before it, pauses included), re-anchored on
        every match so one long drill doesn't push the rest of the day out of place;
      - the length.
    A block also takes: the pieces of its other series ("3х7 мин" recorded as three pieces), pieces running
    at the same time (defence and attack apart), and, with "между сериями бег", the runs between the series.
    Unnamed pieces are matched on time and length alone.
    """
    if not periods:
        return {}
    t0 = periods[0].start
    offsets, clock = {}, 0.0
    for i, b in enumerate(blocks):
        if b.part == 'gym' or BETWEEN.match(b.text or ''):
            continue
        offsets[i] = clock
        clock += float(b.minutes or 0) + float(b.rest_min or 0) * max((b.series or 1) - 1, 0)
        nxt = blocks[i + 1] if i + 1 < len(blocks) else None
        if nxt is not None and BETWEEN.match(nxt.text or '') and nxt.minutes:
            clock += float(nxt.minutes)
    timed = clock > 0
    out, start, drift, used = {}, 0, 0.0, set()
    for i, b in enumerate(blocks):
        if i not in offsets or i in out:
            continue
        best, best_j, best_score = None, None, 0.0
        for j in range(start, min(start + 4, len(periods))):
            p = periods[j]
            if id(p) in used:
                continue
            dur = 1 - min(1, abs(float(b.minutes) - _mins(p)) / max(float(b.minutes), _mins(p), 1)) if b.minutes else 0.3
            at = (p.start - t0).total_seconds() / 60
            align = 1 - min(1, abs(offsets[i] + drift - at) / 15) if timed and b.minutes else 0.3
            if _named(p):
                score = 0.5 * _similar(b, p) + 0.3 * dur + 0.2 * align
            else:
                score = 0.55 * dur + 0.45 * align
            score -= 0.08 * (j - start)
            if score > best_score:
                best, best_j, best_score = p, j, score
        if best is None or best_score < 0.35:
            continue
        group = [best]
        used.add(id(best))
        # pieces that ran at the same time (groups working apart)
        for p in periods:
            if id(p) not in used and abs((p.start - best.start).total_seconds()) <= 120 and p.end > best.start:
                group.append(p)
                used.add(id(p))
        k = periods.index(max(group, key=lambda p: p.end)) + 1
        between = blocks[i + 1] if i + 1 < len(blocks) and BETWEEN.match(blocks[i + 1].text or '') else None
        runs = []
        # the other series, with the runs between them when the plan says so
        for _ in range((b.series or 1) - 1):
            if between is not None and k < len(periods) and id(periods[k]) not in used and not _same_drill(best, periods[k], float(b.rep_min) if b.rep_min else None):
                runs.append(periods[k])
                used.add(id(periods[k]))
                k += 1
            if k >= len(periods) or id(periods[k]) in used or not _same_drill(best, periods[k], float(b.rep_min) if b.rep_min else None):
                break
            group.append(periods[k])
            used.add(id(periods[k]))
            k += 1
        # a drill cut in two by a break («Buildup 12′» + «Buildup 3′», or two unnamed pieces) while the plan said 15 minutes
        while (b.minutes and not b.series and k < len(periods) and id(periods[k]) not in used
               and float(b.minutes) - sum(_mins(p) for p in group) >= 2
               and sum(_mins(p) for p in group) + _mins(periods[k]) <= float(b.minutes) * 1.2 + 2
               and ((_named(best) and _named(periods[k]) and _norm(periods[k].name) == _norm(best.name))
                    or (not _named(best) and not _named(periods[k])
                        and (periods[k].start - max(p.end for p in group)).total_seconds() <= 300))):
            group.append(periods[k])
            used.add(id(periods[k]))
            k += 1
        out[i] = group
        if runs:
            out[i + 1] = runs
        drift = (best.start - t0).total_seconds() / 60 - offsets[i]
        start = k
    return out


def _piece(n: int) -> str:
    """An unnamed OpenField period, by its place in the session."""
    return f'Piece {n}' if (get_language() or 'ru').startswith('en') else f'Отрезок {n}'


def drill_periods(session) -> list:
    """The drills of a recorded session: not halves, rehab or a keepers' period that spans the whole session."""
    total = (session.end - session.start).total_seconds() / 60 if session.end else None
    out = []
    for p in ActivityPeriod.objects.filter(training_session=session).order_by('start'):
        mins = (p.end - p.start).total_seconds() / 60
        if p.role in SKIP_PERIOD_ROLES or re.fullmatch(r'(?i)\s*(gk|gks|goalkeepers?|вратари)\s*', p.name or ''):
            continue
        if total and mins >= 0.8 * total:
            continue
        out.append(p)
    return out


def _pieces_summary(ps, periods, by_period) -> dict:
    """Several pieces as one drill: pieces at the same time are one slot (players weighted), slots in a row add up."""
    slots = []
    for p in sorted(ps, key=lambda p: p.start):
        if slots and p.start < slots[-1]['end']:
            slots[-1]['ps'].append(p)
            slots[-1]['end'] = max(slots[-1]['end'], p.end)
        else:
            slots.append({'start': p.start, 'end': p.end, 'ps': [p]})
    mins, tot, players = 0.0, {'dist': 0.0, 'hsr': 0.0, 'ad': 0.0}, 0
    measured = False
    for sl in slots:
        rows = [x for p in sl['ps'] for x in by_period[p.pk]]
        mins += (sl['end'] - sl['start']).total_seconds() / 60
        players = max(players, len({x.player_id for x in rows}))
        a = _team_avg(rows, set()) if rows else None
        if a:
            measured = True
            for k in tot:
                tot[k] += a[k]
    first = min(ps, key=lambda p: p.start)
    names = []
    for p in sorted(ps, key=lambda p: p.start):
        n = p.name or _piece(periods.index(p) + 1)
        if n not in names:
            names.append(n)
    name = ' + '.join(names[:2]) + (' …' if len(names) > 2 else '')
    return {'id': first.pk, 'name': name + (f' ×{len(ps)}' if len(ps) > 1 and len(names) == 1 else ''), 'parts': len(ps),
            'minutes': round(mins), 'players': players,
            'm_min': round(tot['dist'] / mins) if measured and mins else None,
            'hsr_min': round(tot['hsr'] / mins, 1) if measured and mins else None,
            'ad_min': round(tot['ad'] / mins, 2) if measured and mins else None}


def fact(plan: TrainingPlan, blocks=None) -> dict | None:
    """What OpenField recorded for this plan: the session, its real load against the plan, drill by drill."""
    sessions = list(plan.sessions())
    if not sessions:
        return None
    gk = perf.goalkeepers(plan.team)
    loads = list(PlayerLoad.objects.filter(training_session__in=sessions))
    session = max(sessions, key=lambda s: sum(1 for x in loads if x.training_session_id == s.pk))
    mine = [x for x in loads if x.training_session_id == session.pk]
    avg = _team_avg(mine, gk)
    minutes = round((session.end - session.start).total_seconds() / 60) if session.end else (round(avg['min']) if avg else None)
    usual = _usual_training(plan.team, plan.date, gk) if plan.kind != plan.Kind.MATCH else None
    ratio = round(avg['dist'] / usual, 2) if avg and usual else None
    real = actual_load(ratio)
    verdict = None
    if plan.load and real:
        d = LOAD_ORDER.index(real) - LOAD_ORDER.index(plan.load)
        verdict = 'as_planned' if d == 0 else 'higher' if d > 0 else 'lower'

    blocks = list(blocks if blocks is not None else plan.blocks.all())
    periods = drill_periods(session)
    by_period = defaultdict(list)
    for x in PeriodLoad.objects.filter(period__in=periods):
        if x.player_id not in gk:
            by_period[x.period_id].append(x)
    pairs = match_blocks(blocks, periods)
    rows = []
    for i, b in enumerate(blocks):
        ps = pairs.get(i)
        row = {'title': b.title or b.text[:40], 'part': b.part, 'planned_min': float(b.minutes) if b.minutes else None, 'period': None}
        if ps:
            row['period'] = _pieces_summary(ps, periods, by_period)
        rows.append(row)
    used = {p.pk for ps in pairs.values() for p in ps}
    extra = [{'name': p.name or _piece(periods.index(p) + 1), 'minutes': round((p.end - p.start).total_seconds() / 60)} for p in periods if p.pk not in used]
    return {'session': {'id': session.pk, 'name': session.name, 'md': session.md_code},
            'minutes': minutes, 'planned_minutes': planned_minutes(blocks),
            'team': {k: round(v) for k, v in avg.items()} if avg else None,
            'usual_dist': round(usual) if usual else None, 'ratio': ratio, 'load': real, 'verdict': verdict,
            'blocks': rows, 'unplanned': extra}


# ---------- the season and the library ----------

def season(team, start: date, end: date) -> dict:
    plans = list(TrainingPlan.objects.filter(team=team, date__gte=start, date__lte=end).prefetch_related('blocks'))
    count = lambda attr: dict(sorted(((k, sum(1 for p in plans if getattr(p, attr) == k)) for k in {getattr(p, attr) for p in plans} if k),  # noqa: E731
                                     key=lambda kv: -kv[1]))
    minutes_by_kind = defaultdict(float)
    by_month = defaultdict(lambda: defaultdict(int))
    for p in plans:
        by_month[p.date.strftime('%Y-%m')][p.kind] += 1
        for b in p.blocks.all():
            if b.minutes:
                minutes_by_kind[b.kind or 'other'] += float(b.minutes)
    trainings = [p for p in plans if p.kind in ('training', 'recovery')]
    return {'from': start.isoformat(), 'to': end.isoformat(), 'plans': len(plans), 'trainings': len(trainings),
            'matches': sum(1 for p in plans if p.kind == 'match'), 'rest': sum(1 for p in plans if p.kind == 'rest'),
            'by_kind': count('kind'), 'by_load': count('load'), 'by_stage': count('stage'), 'by_focus': count('focus'),
            'minutes_by_drill': dict(sorted(((k, round(v)) for k, v in minutes_by_kind.items()), key=lambda kv: -kv[1])),
            'by_month': {m: dict(v) for m, v in sorted(by_month.items())},
            'with_fact': sum(1 for p in trainings if p.sessions().exists())}


def library(team, start: date | None = None) -> list[dict]:
    """Every drill the club planned, grouped by what it is (8х8 on 40х30 м), with what it really gave per minute."""
    plans = TrainingPlan.objects.filter(team=team).exclude(kind__in=('match', 'rest')).prefetch_related('blocks')
    if start:
        plans = plans.filter(date__gte=start)
    groups = defaultdict(lambda: {'count': 0, 'planned': [], 'm_min': [], 'hsr_min': [], 'ad_min': [], 'titles': defaultdict(int), 'last': None})
    for plan in plans:
        blocks = [b for b in plan.blocks.all() if b.part != 'gym']
        f = fact(plan, blocks) if blocks else None
        for i, b in enumerate(blocks):
            key = (b.kind or 'other', b.fmt, b.area)
            g = groups[key]
            g['count'] += 1
            g['titles'][b.title] += 1
            g['last'] = max(g['last'] or plan.date, plan.date)
            if b.minutes:
                g['planned'].append(float(b.minutes))
            per = f and f['blocks'][i]['period']
            if per:
                for k in ('m_min', 'hsr_min', 'ad_min'):
                    if per[k] is not None:
                        g[k].append(per[k])
    out = []
    for (kind, fmt, area), g in groups.items():
        avg = lambda xs, d=0: round(mean(xs), d) if xs else None                 # noqa: E731
        out.append({'kind': kind, 'fmt': fmt, 'area': area, 'title': max(g['titles'], key=g['titles'].get),
                    'count': g['count'], 'planned_min': avg(g['planned']), 'measured': len(g['m_min']),
                    'm_min': avg(g['m_min']), 'hsr_min': avg(g['hsr_min'], 1), 'ad_min': avg(g['ad_min'], 2),
                    'last': g['last'].isoformat() if g['last'] else None})
    out.sort(key=lambda r: (-(r['m_min'] or 0) if r['m_min'] else 1, -r['count']))
    return out


def copy_week(team, src_monday: date, dst_monday: date, user=None) -> int:
    """Copy a week of plans: same days, texts and settings; days that already have a plan are kept."""
    n = 0
    shift = dst_monday - src_monday
    for p in TrainingPlan.objects.filter(team=team, date__gte=src_monday, date__lt=src_monday + timedelta(7)):
        if TrainingPlan.objects.filter(team=team, date=p.date + shift, start_time=p.start_time).exists():
            continue
        new = TrainingPlan.objects.create(
            club=p.club, team=team, date=p.date + shift, start_time=p.start_time, place=p.place, kind=p.kind, md_code=p.md_code,
            stage=p.stage, load=p.load, focus=p.focus, tasks=p.tasks, text=p.text, notes='', player_note=p.player_note,
            show_players=p.show_players, created_by=user, updated_by=user)
        save_blocks(new)
        n += 1
    return n


def schedule_for_player(player, today: date, days: int = 7) -> list[dict]:
    """What a player sees: when, where, what kind of day and the note for players. Never the staff's plan or notes."""
    if not player.current_team_id:
        return []
    plans = TrainingPlan.objects.filter(team_id=player.current_team_id, date__gte=today, date__lt=today + timedelta(days),
                                        show_players=True)
    return [{'date': p.date.isoformat(), 'time': p.start_time.strftime('%H:%M') if p.start_time else None, 'place': p.place,
             'kind': p.kind, 'md': p.md_code, 'note': p.player_note} for p in plans]
