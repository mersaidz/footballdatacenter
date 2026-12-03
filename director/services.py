"""
The sporting director's view of the season, built only from what the platform already holds.

- Squad today: who can play, who is out and until when, how many are ready for the next planned match.
- Minutes: each player's share of the team's match minutes, U21 minutes, and whether players who play little
  get their high-speed running in training (their usual week against the regular starters').
- Injuries: burden, days lost by month, the same period last year, and games missed by players who matter.
- Staff work: days whose load matched the plan, weekly load across the season, questionnaire response rate.

No diagnoses, no questionnaire answers: only what the director's role may see.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time, timedelta
from statistics import median

from django.db.models import Q
from django.utils import timezone

from clubs.models import Player
from football.models import Match, PlayerAvailability, PlayerLoad, PlayerMatchKpis, TrainingSession
from football.services import day_load
from football.services import performance as perf
from medical import services as med
from medical.models import Injury
from planning.models import TrainingPlan
from wellness.models import WellnessCheckin

GAME_MIN = 90
KEY_SHARE = 50          # % of minutes that makes a player "key"
LOW_SHARE = 30          # % of minutes under which a player "plays little"


def _dt(d: date):
    return datetime.combine(d, time.min, timezone.get_current_timezone())


def games(team, start: date, end: date) -> list[dict]:
    """The team's games: GPS match sessions, plus event-data matches on days without one."""
    out = {}
    for s in TrainingSession.objects.filter(team=team, session_type='match', start__gte=_dt(start), start__lt=_dt(end + timedelta(1))):
        out[timezone.localtime(s.start).date()] = {'date': timezone.localtime(s.start).date(), 'session': s.pk, 'match': None}
    for m in Match.objects.filter(Q(home_team=team) | Q(away_team=team), kickoff__gte=_dt(start), kickoff__lt=_dt(end + timedelta(1))):
        d = timezone.localtime(m.kickoff).date()
        out.setdefault(d, {'date': d, 'session': None, 'match': m.pk})
    return sorted(out.values(), key=lambda g: g['date'])


def _year_back(d: date) -> date:
    try:
        return d.replace(year=d.year - 1)
    except ValueError:                      # 29 February
        return d.replace(year=d.year - 1, day=28)


def _age(p: Player, on: date) -> int | None:
    if not p.date_of_birth:
        return None
    b = p.date_of_birth
    return on.year - b.year - ((on.month, on.day) < (b.month, b.day))


def minutes(team, start: date, end: date, today: date) -> dict:
    gs = games(team, start, end)
    players = {p.pk: p for p in Player.objects.filter(current_team=team)}
    gk = perf.goalkeepers(team)
    mins = defaultdict(float)
    apps = defaultdict(int)
    sess = [g['session'] for g in gs if g['session']]
    for row in PlayerLoad.objects.filter(training_session_id__in=sess, player_id__in=players):
        m = float(row.duration_min or 0)
        if m > 0:
            mins[row.player_id] += m
            apps[row.player_id] += 1
    match_ids = [g['match'] for g in gs if g['match']]
    per_match = defaultdict(float)
    for k in PlayerMatchKpis.objects.filter(match_id__in=match_ids, player_id__in=players):
        per_match[(k.player_id, k.match_id)] += k.play_seconds / 60
    for (pid, _m), m in per_match.items():
        if m > 0:
            mins[pid] += m
            apps[pid] += 1
    possible = len(gs) * GAME_MIN
    season_year = end.year
    rows = []
    for pid, p in players.items():
        age = _age(p, date(season_year, 1, 1))
        share = round(mins[pid] / possible * 100) if possible else None
        rows.append({'player_id': pid, 'name': p.display_name, 'n': p.shirt_number, 'position': p.primary_position, 'gk': pid in gk,
                     'age': age, 'u21': age is not None and age < 21, 'apps': apps[pid], 'minutes': round(mins[pid]), 'share': share})
    rows.sort(key=lambda r: -r['minutes'])
    total = sum(r['minutes'] for r in rows)
    u21 = sum(r['minutes'] for r in rows if r['u21'])

    # Players who play little: do they get their high-speed running in training? Last 4 weeks, per week.
    lo = today - timedelta(28)
    hsr = defaultdict(float)
    for row in PlayerLoad.objects.filter(player_id__in=players, training_session__start__gte=_dt(lo),
                                         training_session__start__lt=_dt(today + timedelta(1))):
        hsr[row.player_id] += float(row.hsr_distance_m or 0) / 4
    starters = [hsr[r['player_id']] for r in rows if (r['share'] or 0) >= 60 and not r['gk'] and hsr[r['player_id']]]
    ref = median(starters) if starters else None
    for r in rows:
        r['hsr_week'] = round(hsr[r['player_id']]) if hsr[r['player_id']] else None
        r['hsr_vs_starters'] = round(hsr[r['player_id']] / ref * 100) if ref and hsr[r['player_id']] else None
    return {'games': len(gs), 'possible': possible, 'players': rows, 'u21_minutes': u21,
            'u21_share': round(u21 / total * 100) if total else None, 'starters_hsr_week': round(ref) if ref else None,
            'low_share': LOW_SHARE, 'key_share': KEY_SHARE}


def squad_today(team, today: date) -> dict:
    st = perf.squad_status(team)
    counts = defaultdict(int)
    for p in st['players']:
        counts[p['level']] += 1
    open_ = list(PlayerAvailability.objects.filter(player__current_team=team, actual_return__isnull=True, start_date__lte=today)
                 .select_related('player', 'injury'))
    out = [{'player_id': e.player_id, 'name': e.player.display_name, 'status': e.status, 'reason': e.reason,
            'since': e.start_date.isoformat(), 'expected_return': e.expected_return.isoformat() if e.expected_return else None,
            'region': e.injury.body_region if e.injury_id else None, 'side': e.injury.side if e.injury_id else None,
            'tissue': e.injury.tissue if e.injury_id else None} for e in open_ if e.status != 'available']
    nxt = TrainingPlan.objects.filter(team=team, kind='match', date__gte=today).order_by('date').first()
    match = None
    if nxt:
        squad = Player.objects.filter(current_team=team).count()
        out_then = sum(1 for e in open_ if e.status == 'unavailable' and (e.expected_return is None or e.expected_return > nxt.date))
        doubt = sum(1 for e in open_ if e.status == 'modified' or (e.status == 'unavailable' and e.expected_return and e.expected_return <= nxt.date))
        match = {'date': nxt.date.isoformat(), 'focus': nxt.focus, 'ready': squad - out_then - doubt, 'doubtful': doubt, 'out': out_then}
    return {'as_of': st['as_of'], 'counts': dict(counts), 'squad': len(st['players']), 'out': out, 'next_match': match}


def injuries(club, team, start: date, end: date, today: date, minutes_rows: list[dict]) -> dict:
    now = med.summary(club, start, end, medical=False, today=today)
    prev = med.summary(club, _year_back(start), _year_back(min(end, today)), medical=False, today=today)
    by_month = defaultdict(int)
    injs = list(Injury.objects.filter(club=club, date__lte=end).filter(Q(return_date__isnull=True) | Q(return_date__gte=start)).select_related('player'))
    for i in injs:
        d, stop = max(i.date, start), min(i.return_date or today, end + timedelta(1))
        while d < stop:
            by_month[d.strftime('%Y-%m')] += 1
            d += timedelta(1)
    share = {r['player_id']: r['share'] or 0 for r in minutes_rows}
    gdates = [g['date'] for g in games(team, start, end)]
    missed = []
    for i in injs:
        stop = i.return_date or today
        n = sum(1 for g in gdates if i.date <= g < stop)
        if n:
            missed.append({'player_id': i.player_id, 'name': i.player.display_name, 'region': i.body_region, 'games': n,
                           'share': share.get(i.player_id), 'key': share.get(i.player_id, 0) >= KEY_SHARE, 'back': i.return_date is not None})
    missed.sort(key=lambda r: (-r['key'], -r['games']))
    return {'now': now, 'last_year': {k: prev[k] for k in ('injuries', 'time_loss', 'days_lost', 'burden', 'incidence', 'exposure')},
            'days_by_month': dict(sorted(by_month.items())), 'games_missed': missed,
            'key_games_missed': sum(r['games'] for r in missed if r['key'])}


def staff(team, start: date, end: date, today: date) -> dict:
    # Plan against what happened: the last 8 weeks of planned training days that have GPS data.
    lo = max(start, today - timedelta(56))
    verdicts = defaultdict(int)
    corridor = defaultdict(int)
    for plan in TrainingPlan.objects.filter(team=team, kind__in=('training', 'recovery'), date__gte=lo, date__lte=min(end, today)):
        day = day_load.judge_day(team, plan.date, plan.md_code)
        if not day:
            continue
        verdicts[day_load.load_verdict(plan.load, day.get('load')) or 'no_plan_load'] += 1
        v = (day.get('vs_match') or {}).get('verdict')
        corridor[v or 'not_ready'] += 1
    # Weekly load across the season: distance and HSR per player who trained that week.
    weeks = defaultdict(lambda: {'dist': 0.0, 'hsr': 0.0, 'players': set(), 'sessions': set()})
    for row in PlayerLoad.objects.filter(training_session__team=team, training_session__start__gte=_dt(start),
                                         training_session__start__lt=_dt(end + timedelta(1))).select_related('training_session'):
        d = timezone.localtime(row.training_session.start).date()
        wk = (d - timedelta(d.weekday())).isoformat()
        w = weeks[wk]
        w['dist'] += float(row.total_distance_m or 0)
        w['hsr'] += float(row.hsr_distance_m or 0)
        w['players'].add(row.player_id)
        w['sessions'].add(row.training_session_id)
    checkins = defaultdict(int)
    for c in WellnessCheckin.objects.filter(player__current_team=team, date__gte=start, date__lte=end).values_list('date', flat=True):
        checkins[(c - timedelta(c.weekday())).isoformat()] += 1
    used = sum(checkins.values()) > 0                     # a club that does not use the questionnaire gets "—", not 0 %
    weekly = []
    for wk, w in sorted(weeks.items()):
        n = len(w['players'])
        if n < 5:                                          # a rehab group or a single player is not the team's week
            continue
        weekly.append({'week': wk, 'sessions': len(w['sessions']), 'players': n, 'dist_km': round(w['dist'] / n / 1000, 1),
                       'hsr_m': round(w['hsr'] / n), 'checkin_rate': min(100, round(checkins[wk] / (n * 7) * 100)) if used else None})
    rates = [w['checkin_rate'] for w in weekly[-4:] if w['checkin_rate'] is not None]
    return {'plan_from': lo.isoformat(), 'plan_verdicts': dict(verdicts), 'corridor': dict(corridor), 'weekly': weekly,
            'checkin_rate_4w': round(sum(rates) / len(rates)) if rates else None}


def overview(club, start: date, end: date, today: date | None = None) -> dict:
    today = today or timezone.localdate()
    team = perf.own_team(club)
    # "Recent" windows (4 weeks of HSR, 8 weeks of plans) end at the last recorded day, so a pause or old data still reads.
    last = perf.last_session_day(team)
    anchor = min(today, end, last) if last else min(today, end)
    m = minutes(team, start, end, anchor)
    return {'from': start.isoformat(), 'to': end.isoformat(), 'team': team.name, 'recent_to': anchor.isoformat(),
            'squad': squad_today(team, today), 'minutes': m,
            'injuries': injuries(club, team, start, end, today, m['players']),
            'staff': staff(team, start, end, anchor)}
