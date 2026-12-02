"""
Injury numbers the way UEFA's elite club injury study and the IOC consensus count them.

- Exposure: hours each own-squad player was recorded in matches and in training (GPS duration), so
  only sessions with data count. Incidence = injuries per 1000 h; burden = days lost per 1000 h.
- Severity by days lost: slight 1–3, minor 4–7, moderate 8–28, severe > 28 (Fuller et al. 2006).
- Load before an injury: the last 7 days against the usual week of the 4 weeks before them
  (uncoupled acute:chronic), for distance and high-speed running. It shows what happened, not a cause.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta

from django.db.models import Q, Sum
from django.utils import timezone

from football.models import PlayerLoad

from .models import Injury

# IOC 2020 pathology types per tissue (Bahr et al. 2020, table 4), kept to what football staff use.
PATHOLOGIES = {
    'muscle_tendon': ['muscle_injury', 'muscle_contusion', 'muscle_compartment', 'tendinopathy', 'tendon_rupture'],
    'ligament_joint': ['joint_sprain', 'chronic_instability'],
    'bone': ['fracture', 'bone_stress', 'bone_contusion', 'avulsion'],
    'cartilage': ['cartilage_injury', 'arthritis', 'synovitis', 'bursitis'],
    'nervous': ['concussion', 'nerve_injury'],
    'superficial': ['contusion', 'laceration', 'abrasion'],
    'vessels': ['vascular_trauma'],
    'tissue_unspecified': ['unspecified'],
}
SEVERITY = (('slight', 3), ('minor', 7), ('moderate', 28))


def severity(days: int | None) -> str:
    if days is None:
        return 'ongoing'
    if days == 0:
        return 'no_time_loss'
    for name, top in SEVERITY:
        if days <= top:
            return name
    return 'severe'


def _day(dt) -> date:
    return timezone.localtime(dt).date() if timezone.is_aware(dt) else dt.date()


def _own_loads(club):
    return PlayerLoad.objects.filter(club=club, player__current_team__is_own=True)


def exposure(club, start: date, end: date) -> dict:
    """Hours of match and training recorded for the own squad between two dates (inclusive)."""
    tz = timezone.get_current_timezone()
    lo = datetime.combine(start, time.min, tz)
    hi = datetime.combine(end + timedelta(days=1), time.min, tz)
    loads = _own_loads(club)
    in_sessions = loads.filter(training_session__start__gte=lo, training_session__start__lt=hi)
    # A game recorded by GPS is a session of type "match" (or a load on an event-data Match); count each once.
    match = ((loads.filter(match__kickoff__gte=lo, match__kickoff__lt=hi).aggregate(m=Sum('duration_min'))['m'] or 0)
             + (in_sessions.filter(training_session__session_type='match').aggregate(m=Sum('duration_min'))['m'] or 0))
    train = in_sessions.exclude(training_session__session_type='match').aggregate(m=Sum('duration_min'))['m'] or 0
    return {'match_h': round(float(match) / 60, 1), 'training_h': round(float(train) / 60, 1),
            'total_h': round((float(match) + float(train)) / 60, 1)}


def _per_1000(n: float, hours: float) -> float | None:
    return round(n / hours * 1000, 1) if hours else None


def days_lost_in(inj: Injury, start: date, end: date, today: date) -> int:
    """Days of this injury that fall inside the period; an open injury counts up to today."""
    stop = inj.return_date or today
    a, b = max(inj.date, start), min(stop, end + timedelta(days=1))
    return max(0, (b - a).days)


def summary(club, start: date, end: date, *, medical: bool, today: date | None = None) -> dict:
    today = today or timezone.localdate()
    injuries = list(Injury.objects.filter(club=club, date__gte=start, date__lte=end).select_related('player'))
    exp = exposure(club, start, end)
    lost = sum(days_lost_in(i, start, end, today) for i in injuries)
    time_loss = [i for i in injuries if i.return_date is None or i.days_lost > 0]
    by_region: dict[str, dict] = defaultdict(lambda: {'n': 0, 'days': 0})
    for i in injuries:
        by_region[i.body_region]['n'] += 1
        by_region[i.body_region]['days'] += days_lost_in(i, start, end, today)
    out = {
        'from': start.isoformat(), 'to': end.isoformat(), 'exposure': exp,
        'injuries': len(injuries), 'time_loss': len(time_loss), 'days_lost': lost,
        'incidence': _per_1000(len(time_loss), exp['total_h']),
        'incidence_match': _per_1000(sum(1 for i in time_loss if i.context == 'match'), exp['match_h']),
        'incidence_training': _per_1000(sum(1 for i in time_loss if i.context == 'training'), exp['training_h']),
        'burden': _per_1000(lost, exp['total_h']),
        'by_region': sorted(({'region': k, **v} for k, v in by_region.items()), key=lambda r: (-r['days'], -r['n'])),
        'by_severity': dict(Counter(severity(i.days_lost) for i in injuries)),
        'by_context': dict(Counter(i.context for i in injuries)),
        'by_tissue': dict(Counter(i.tissue for i in injuries)),
    }
    if medical:
        out['by_mechanism'] = dict(Counter(i.mechanism or 'unknown' for i in injuries))
        out['recurrent'] = sum(1 for i in injuries if i.recurrence != 'new')
    return out


def load_before(inj: Injury) -> dict:
    """The 7 days before the injury against the usual week of the 28 days before them."""
    def window(a: date, b: date):
        tz = timezone.get_current_timezone()
        lo, hi = datetime.combine(a, time.min, tz), datetime.combine(b, time.min, tz)
        rows = PlayerLoad.objects.filter(club_id=inj.club_id, player_id=inj.player_id).filter(
            Q(match__kickoff__gte=lo, match__kickoff__lt=hi) | Q(training_session__start__gte=lo, training_session__start__lt=hi))
        agg = rows.aggregate(d=Sum('total_distance_m'), h=Sum('hsr_distance_m'))
        return rows.count(), float(agg['d'] or 0), float(agg['h'] or 0)

    acute_n, acute_d, acute_h = window(inj.date - timedelta(7), inj.date)
    chronic_n, chronic_d, chronic_h = window(inj.date - timedelta(35), inj.date - timedelta(7))
    week_d, week_h = chronic_d / 4, chronic_h / 4
    ratio = lambda a, c: round(a / c, 2) if c else None   # noqa: E731
    return {'sessions_7d': acute_n, 'sessions_28d': chronic_n,
            'distance_7d': round(acute_d), 'distance_usual_week': round(week_d), 'distance_ratio': ratio(acute_d, week_d),
            'hsr_7d': round(acute_h), 'hsr_usual_week': round(week_h), 'hsr_ratio': ratio(acute_h, week_h),
            'enough_history': chronic_n >= 8}
