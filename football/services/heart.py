"""
Internal against external load: how hard the heart worked (OpenField Heart Rate Exertion, from the chest strap)
for each unit of PlayerLoad (what the body did). The same work at a higher heart cost than the player's usual
is an early sign of fatigue, illness, heat or lost fitness; a lower cost, of better fitness.
(Internal/external ratio as in Impellizzeri et al. 2019, Int J Sports Physiol Perform 14:270-273.)
Only sessions with a strap worn count (OpenField sends 0 without one).
"""
from __future__ import annotations

from datetime import date, timedelta
from statistics import mean, pstdev

from django.utils import timezone

from football.models import PlayerLoad

MIN_SESSIONS = 5


def ratio_series(player, days: int = 56, today: date | None = None) -> dict:
    today = today or timezone.localdate()
    last = (PlayerLoad.objects.filter(player=player, training_session__isnull=False)
            .order_by('-training_session__start').values_list('training_session__start', flat=True).first())
    if last is not None:                       # the window ends at his last recorded session (a break or old data still reads)
        today = min(today, timezone.localtime(last).date())
    rows = (PlayerLoad.objects.filter(player=player, training_session__start__date__gte=today - timedelta(days=days),
                                      training_session__start__date__lte=today)
            .select_related('training_session').order_by('training_session__start'))
    pts = []
    for r in rows:
        ex = (r.extra_metrics or {}).get('heart_rate_exertion')
        pl = float(r.player_load or 0)
        try:
            ex = float(ex)
        except (TypeError, ValueError):
            continue
        if ex > 0 and pl > 20:                 # a few minutes of warm-up only says nothing
            s = r.training_session
            pts.append({'date': timezone.localtime(s.start).date().isoformat(), 'session_id': s.pk, 'md': s.md_code,
                        'match': s.session_type == 'match', 'ratio': round(ex / pl, 3),
                        'hr_avg': (r.extra_metrics or {}).get('mean_heart_rate') or None,
                        'hr_avg_pct': (r.extra_metrics or {}).get('percentage_avg_heart_rate') or None})
    out = {'points': pts, 'baseline': None, 'latest': None, 'flag': None, 'min_sessions': MIN_SESSIONS}
    if len(pts) > MIN_SESSIONS:
        base = [p['ratio'] for p in pts[:-1]][-20:]
        m, sd = mean(base), pstdev(base)
        last = pts[-1]
        out['baseline'] = {'mean': round(m, 3), 'sd': round(sd, 3), 'sessions': len(base)}
        out['latest'] = last
        pct = round((last['ratio'] / m - 1) * 100) if m else None
        out['latest_vs_usual_pct'] = pct
        out['flag'] = 'higher' if last['ratio'] > m + sd and pct and pct >= 10 else 'lower' if last['ratio'] < m - sd and pct and pct <= -10 else 'usual'
    return out
