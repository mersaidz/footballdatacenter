from __future__ import annotations

import logging
from datetime import date, timedelta
from statistics import mean, pstdev

from django.utils import timezone

from .clients import CLIENTS, WearableError
from .models import WearableConnection, WearableDaily

logger = logging.getLogger(__name__)
FIELDS = ('hrv_ms', 'rhr', 'recovery_score', 'sleep_minutes', 'sleep_score', 'respiratory_rate', 'spo2', 'skin_temp_delta')


def sync(conn: WearableConnection, days: int = 14, today: date | None = None) -> int:
    """Fetch the last `days` nights; returns rows written. Errors are kept on the connection for the staff to see."""
    client = CLIENTS[conn.provider]
    today = today or timezone.localdate()
    try:
        client.ensure_token(conn)
        rows = client.daily(conn, today - timedelta(days=days), today)
    except WearableError as e:
        conn.last_error = str(e)[:300]
        conn.save(update_fields=['last_error', 'updated_at'])
        return 0
    except Exception as e:                      # network, provider outage: try again next time
        logger.warning('%s sync failed for player %s: %s', conn.provider, conn.player_id, type(e).__name__)
        conn.last_error = type(e).__name__
        conn.save(update_fields=['last_error', 'updated_at'])
        return 0
    for d, values in rows.items():
        WearableDaily.objects.update_or_create(club_id=conn.club_id, player_id=conn.player_id, provider=conn.provider, date=d,
                                               defaults={k: values.get(k) for k in FIELDS})
    conn.last_sync_at, conn.last_error = timezone.now(), ''
    conn.save(update_fields=['last_sync_at', 'last_error', 'updated_at'])
    return len(rows)


def sync_club(club, days: int = 14) -> dict:
    out = {'connections': 0, 'rows': 0, 'errors': 0}
    for conn in WearableConnection.objects.filter(club=club, is_active=True):
        out['connections'] += 1
        n = sync(conn, days)
        out['rows'] += n
        out['errors'] += bool(conn.last_error)
    return out


def recovery(player, days: int = 28, today: date | None = None) -> dict:
    """Nightly values and where today sits against the player's own last 28 nights (HRV below mean − 1 SD = flag)."""
    today = today or timezone.localdate()
    rows = list(WearableDaily.objects.filter(player=player, date__gte=today - timedelta(days=days), date__lte=today).order_by('date'))
    hrv = [float(r.hrv_ms) for r in rows if r.hrv_ms is not None]
    rhr = [r.rhr for r in rows if r.rhr is not None]
    last = rows[-1] if rows else None
    out = {'days': [{'date': r.date.isoformat(), 'provider': r.provider, **{k: (float(getattr(r, k)) if getattr(r, k) is not None else None)
                                                                              for k in FIELDS}} for r in rows],
           'latest': None, 'baseline': None}
    if len(hrv) >= 7:
        base = hrv[:-1] if last and last.hrv_ms is not None else hrv
        out['baseline'] = {'hrv_mean': round(mean(base), 1), 'hrv_sd': round(pstdev(base), 1),
                           'rhr_mean': round(mean(rhr), 1) if rhr else None, 'nights': len(base)}
    if last:
        flag = None
        b = out['baseline']
        if b and last.hrv_ms is not None:
            v = float(last.hrv_ms)
            flag = 'low' if v < b['hrv_mean'] - b['hrv_sd'] else 'high' if v > b['hrv_mean'] + b['hrv_sd'] else 'normal'
        out['latest'] = {**out['days'][-1], 'hrv_flag': flag, 'fresh': last.date >= today - timedelta(days=1)}
    return out
