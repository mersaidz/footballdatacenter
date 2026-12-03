from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from typing import Callable

from django.contrib.contenttypes.models import ContentType
from django.db import transaction
from django.db.models import Q
from django.utils.translation import gettext as _

from clubs.models import Player
from football.models import ActivityPeriod, PlayerLoad, TrainingSession
from football.services import performance as perf
from providers.models import ExternalIdentity, Provider, ProviderAccount

from . import compute as C
from .models import MatchZones, PlayerZones, Venue

HSR_DEFAULT, SPRINT_DEFAULT = 19.8, 25.2
HALVES = (ActivityPeriod.Role.FIRST_HALF, ActivityPeriod.Role.SECOND_HALF, ActivityPeriod.Role.EXTRA_TIME_1,
          ActivityPeriod.Role.EXTRA_TIME_2)


class ZonesError(Exception):
    """A reason the staff can fix: no venue, halves not marked, no OpenField link."""


def _ext_id(club, obj, entity) -> str | None:
    ct = ContentType.objects.get_for_model(obj)
    row = ExternalIdentity.objects.filter(club=club, provider=Provider.CATAPULT_OPENFIELD, entity_type=entity,
                                          content_type=ct, object_id=obj.pk).first()
    return row.external_id if row else None


def thresholds(club) -> tuple[float, float]:
    acc = ProviderAccount.objects.filter(club=club, provider=Provider.CATAPULT_OPENFIELD).first()
    cfg = (acc.config if acc else None) or {}
    return float(cfg.get('hsr_threshold_kmh') or HSR_DEFAULT), float(cfg.get('sprint_threshold_kmh') or SPRINT_DEFAULT)


def openfield_fetch(club) -> Callable[[str, str], list]:
    from providers.connectors.openfield import OpenFieldConnector
    acc = ProviderAccount.objects.filter(club=club, provider=Provider.CATAPULT_OPENFIELD).first()
    conn = OpenFieldConnector(acc)

    def fetch(activity_id, athlete_id):
        payload = conn.client.get(f'/activities/{activity_id}/athletes/{athlete_id}/sensor', {'stream_type': 'gps'}) or []
        block = payload[0] if isinstance(payload, list) and payload else payload
        return (block or {}).get('data') or []
    return fetch


def _points(raw) -> list[tuple]:
    pts = []
    for d in raw:
        try:
            pts.append((d['ts'] + (d.get('cs') or 0) / 100, float(d.get('v') or 0), float(d.get('lat') or 0), float(d.get('long') or 0)))
        except (KeyError, TypeError, ValueError):
            continue
    pts.sort()
    return pts


PARALLEL = 4            # downloads at once: a match's 10 Hz is ~3 MB per player; OpenField allows ~1000 requests a window


def load_streams(session, activity: str, fetch, progress: Callable[[int, int], None] | None = None) -> dict[int, list]:
    """Every player's 10 Hz points of the activity: {player_id: [(t, v, lat, lon)]}, a few downloads in parallel."""
    from concurrent.futures import ThreadPoolExecutor, as_completed
    player_ids = set(PlayerLoad.objects.filter(training_session=session).values_list('player_id', flat=True))
    todo = [(p.pk, ath) for p in Player.objects.filter(pk__in=player_ids)
            if (ath := _ext_id(session.club, p, ExternalIdentity.EntityType.PLAYER))]
    streams: dict[int, list] = {}
    with ThreadPoolExecutor(max_workers=PARALLEL) as pool:              # only HTTP in the threads, no database
        futures = {pool.submit(fetch, activity, ath): pid for pid, ath in todo}
        for done, f in enumerate(as_completed(futures), start=1):
            pts = _points(f.result())
            if pts:
                streams[futures[f]] = pts
            if progress:
                progress(done, len(todo))
    return streams


def _halves(session):
    periods = list(ActivityPeriod.objects.filter(training_session=session, role__in=HALVES).order_by('start'))
    if not periods:
        raise ZonesError(_('This session has no periods marked as halves (Settings → Periods).'))
    return [(p.start.timestamp(), p.end.timestamp()) for p in periods]


def regulars(streams: dict[int, list], halves) -> dict[int, set[int]]:
    """
    Per half, the players on the pitch for (nearly) all of it: distance in the half at least 60 % of the most any
    player ran. Substitutes on the bench or warming up behind the touchline would widen the pitch and blur the
    kick-off line-up, so only these players' positions are used to find the pitch and the direction.
    """
    dist = {i: {} for i in range(1, len(halves) + 1)}
    for pid, pts in streams.items():
        for t, v, _lat, _lon in pts:
            h = C.half_of(t, halves)
            if h:
                dist[h][pid] = dist[h].get(pid, 0) + max(0.0, v) * C.SAMPLE_S
    return {h: {pid for pid, m in d.items() if d and m >= 0.6 * max(d.values())} for h, d in dist.items()}


def detect_venue(session: TrainingSession, *, fetch=None, streams=None, progress=None) -> tuple[Venue, dict]:
    """A draft venue from where the players ran in the halves (saved, not home); the streams come back for reuse."""
    halves = _halves(session)
    activity = _ext_id(session.club, session, ExternalIdentity.EntityType.TRAINING_SESSION)
    if not activity:
        raise ZonesError(_('This session is not linked to an OpenField activity.'))
    streams = streams if streams is not None else load_streams(session, activity, fetch or openfield_fetch(session.club), progress)
    on = regulars(streams, halves)
    found = C.detect_pitch([(lat, lon) for pid, pts in streams.items() for t, v, lat, lon in pts
                            if (h := C.half_of(t, halves)) and pid in on.get(h, ())])
    if found is None:
        raise ZonesError(_('Too little GPS data in the halves to find the pitch.'))
    corners = dict(bl_lat=found['bl'][0], bl_lon=found['bl'][1], br_lat=found['br'][0], br_lon=found['br'][1],
                   tl_lat=found['tl'][0], tl_lon=found['tl'][1])
    name = f'GPS · {session.name}'[:120]            # the same in every language, so reruns find it
    same = list(Venue.objects.filter(club=session.club, name=name).order_by('pk'))
    v = same[0] if same else Venue(club=session.club, name=name, is_home=False)
    for k, val in corners.items():
        setattr(v, k, val)
    v.save()
    for dup in same[1:]:                                   # earlier runs may have left copies; matches move to the one kept
        MatchZones.objects.filter(venue=dup).update(venue=v)
        dup.delete()
    return v, streams


def compute_session(session: TrainingSession, *, venue: Venue | None = None, attack: str | None = None,
                    fetch: Callable[[str, str], list] | None = None, streams: dict | None = None,
                    progress: Callable[[int, int], None] | None = None) -> MatchZones:
    club = session.club
    prev = MatchZones.objects.filter(training_session=session).select_related('venue').first()
    venue = venue or (prev and prev.venue) or Venue.objects.filter(club=club, is_home=True).first()
    if venue is None:
        raise ZonesError(_('Add the pitch corners of the venue in Settings → Venues first.'))
    halves = _halves(session)
    activity = _ext_id(club, session, ExternalIdentity.EntityType.TRAINING_SESSION)
    if not activity:
        raise ZonesError(_('This session is not linked to an OpenField activity.'))
    g = venue.geometry()
    bl = (venue.bl_lat, venue.bl_lon)
    gk = perf.goalkeepers(session.team)
    hsr, spr = thresholds(club)
    streams = streams if streams is not None else load_streams(session, activity, fetch or openfield_fetch(club), progress)

    # Which way did we attack? The kick-off line-up, then the goalkeeper, then the staff.
    kick = defaultdict(list)
    gk_xs = []
    on = regulars(streams, halves)
    for pid, pts in streams.items():
        for t, v, lat, lon in pts:
            if not lat and not lon:
                continue
            for i, (a, _b) in enumerate(halves[:2], start=1):
                if a <= t < a + C.KICKOFF_S and pid in on.get(i, ()):            # the bench is not in the line-up
                    kick[i].append(C.project(g, *bl, lat, lon)[0])
            if pid in gk and halves[0][0] <= t < halves[0][1]:
                gk_xs.append(C.project(g, *bl, lat, lon)[0])
    found, checked = C.attack_from_kickoff(kick, g['length'])
    source = MatchZones.Source.KICKOFF
    if found is None or not checked:
        by_gk = C.attack_from_goalkeeper(gk_xs, g['length'])
        if found is None and by_gk:
            found, source = by_gk, MatchZones.Source.GOALKEEPER
        elif found and by_gk and by_gk == found:
            checked = True                     # the kick-off of one half and the keeper agree
    existing = prev.attack_override if prev else ''
    override = attack if attack in ('br', 'bl') else ('' if attack == 'auto' else existing)
    if override:
        found, checked, source = override, True, MatchZones.Source.MANUAL
    if found is None:
        raise ZonesError(_('Could not tell the attacking direction from the data: set it by hand.'))

    with transaction.atomic():
        mz, _c = MatchZones.objects.update_or_create(
            training_session=session, defaults=dict(club=club, venue=venue, attack_first=found, direction_source=source,
                                                    direction_checked=checked, attack_override=override or '', hsr_kmh=hsr, sprint_kmh=spr))
        mz.players.all().delete()
        for pid, pts in streams.items():
            r = C.zones(pts, halves, g, bl, found, hsr, spr)
            PlayerZones.objects.create(club=club, parent=mz, player_id=pid, values=r['values'], rows=r['rows'], no_gps_rows=r['no_gps_rows'])
    return mz


def result(mz: MatchZones) -> dict:
    rows = list(mz.players.select_related('player'))
    team = {k: defaultdict(float) for k in ('dist', 'hsr', 'spr')}
    for r in rows:
        for kind, vals in r.values.items():
            for z, m in vals.items():
                team[kind][z] += m
    g = mz.venue.geometry()
    return {'venue': {'id': mz.venue_id, 'name': mz.venue.name, 'length': round(g['length'], 1), 'width': round(g['width'], 1),
                      'issues': mz.venue.issues()},
            'attack_first': mz.attack_first, 'direction_source': mz.direction_source, 'direction_checked': mz.direction_checked,
            'hsr_kmh': mz.hsr_kmh, 'sprint_kmh': mz.sprint_kmh, 'computed_at': mz.computed_at.isoformat(),
            'team': {k: {z: round(m) for z, m in v.items()} for k, v in team.items()},
            'players': sorted(({'player_id': r.player_id, 'name': r.player.display_name, 'n': r.player.shirt_number,
                                'values': {k: {z: round(m) for z, m in v.items()} for k, v in r.values.items()},
                                'no_gps_s': round(r.no_gps_rows * C.SAMPLE_S), 'off_pitch_m': round(r.values.get('dist', {}).get('off_pitch', 0))} for r in rows), key=lambda x: -(x['values'].get('hsr', {}).get('total') or 0))}


def season(player, start, end) -> dict:
    rows = PlayerZones.objects.filter(player=player, parent__training_session__start__date__gte=start,
                                      parent__training_session__start__date__lte=end).select_related('parent__training_session')
    tot = {k: defaultdict(float) for k in ('dist', 'hsr', 'spr')}
    n = 0
    for r in rows:
        n += 1
        for kind, vals in r.values.items():
            for z, m in vals.items():
                tot[kind][z] += m
    return {'matches': n, 'values': {k: {z: round(m) for z, m in v.items()} for k, v in tot.items()}}


def pending_sessions(club, since=None):
    qs = TrainingSession.objects.filter(club=club, session_type='match', zones__isnull=True)
    if since:
        qs = qs.filter(start__date__gte=since)
    return qs.filter(periods__role__in=HALVES).distinct()
