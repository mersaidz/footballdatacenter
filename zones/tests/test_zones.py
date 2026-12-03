from datetime import datetime, timedelta, timezone

import pytest

from clubs.models import Player, Team
from football.models import ActivityPeriod, PlayerLoad, TrainingSession
from providers.models import ExternalIdentity, Provider
from providers.services import identity
from zones import compute as C
from zones import services as svc
from zones.models import MatchZones, PlayerZones, Venue

pytestmark = pytest.mark.django_db
T0 = datetime(2026, 8, 16, 19, 40, tzinfo=timezone.utc)
CORNERS = dict(bl_lat=43.2389, bl_lon=76.8897, br_lat=43.23922478, br_lon=76.89091666, tl_lat=43.23947789, tl_lon=76.88941322)


def latlon(v: Venue, x, y):
    g = v.geometry()
    east = x * g['le'] / g['length'] + y * g['we'] / g['width']
    north = x * g['ln'] / g['length'] + y * g['wn'] / g['width']
    return v.bl_lat + north / 110574.0, v.bl_lon + east / g['kx']


def stream(v, segments):
    """segments: [(t_from_s, t_to_s, x, y, speed)] → OpenField 10 Hz rows."""
    rows = []
    for a, b, x, y, sp in segments:
        for k in range(int((b - a) * 10)):
            t = T0.timestamp() + a + k / 10
            lat, lon = latlon(v, x, y) if x is not None else (0, 0)
            rows.append({'ts': int(t), 'cs': int(round((t - int(t)) * 100)), 'v': sp, 'lat': lat, 'long': lon})
    return rows


def test_geometry_matches_the_template():
    g = Venue(**CORNERS).geometry()
    assert 100 < g['length'] < 110 and 64 < g['width'] < 72 and abs(g['angle'] - 90) < 3 and g['tl_left']


@pytest.fixture
def match(club):
    team = Team.objects.create(club=club, name='First', is_own=True)
    venue = Venue.objects.create(club=club, name='Home', is_home=True, **CORNERS)
    s = TrainingSession.objects.create(club=club, team=team, start=T0, end=T0 + timedelta(minutes=25), session_type='match', md_code='MD')
    identity.link(club, Provider.CATAPULT_OPENFIELD, ExternalIdentity.EntityType.TRAINING_SESSION, 'ACT', s, method=ExternalIdentity.Method.CREATED)
    for i, (a, b, role) in enumerate([(0, 600, 'first_half'), (700, 1300, 'second_half')]):
        ActivityPeriod.objects.create(club=club, training_session=s, provider='catapult_openfield', external_id=f'p{i}', name=role,
                                      normalized_name=role, start=T0 + timedelta(seconds=a), end=T0 + timedelta(seconds=b), role=role)
    players = []
    for i in range(11):
        p = Player.objects.create(club=club, full_name=f'P{i}', current_team=team, shirt_number=i + 1)
        identity.link(club, Provider.CATAPULT_OPENFIELD, ExternalIdentity.EntityType.PLAYER, f'ath{i}', p, method=ExternalIdentity.Method.CREATED)
        PlayerLoad.objects.create(club=club, player=p, training_session=s, provider='of', duration_min=20)
        players.append(p)
    return s, venue, players


def fake_fetch(venue, second_half_kickoff_x=75, flip_y=False):
    def fetch(activity, ath):
        i = int(ath[3:])
        segs = [(0, 10, 30, 34, 0.5), (700, 710, second_half_kickoff_x, 34, 0.5)]     # kick-off: our half is at BL in the 1st half
        if i == 0:
            segs += [(100, 110, 90, 60, 7.0),          # 1st half: sprinting deep in the BR end, on the TL side
                     (800, 810, 15, 60, 6.0),          # 2nd half: HSR near the BL goal (now our attacking end), TL side
                     (900, 905, None, None, 5.0),      # 5 s without a position
                     (650, 660, 50, 30, 8.0),          # half-time: not counted
                     (300, 310, 50, -12, 2.0)]         # warming up 12 m behind the touchline: off the pitch
        return stream(venue, segs)
    return fetch


def test_zones_of_a_match(match):
    s, venue, players = match
    mz = svc.compute_session(s, fetch=fake_fetch(venue))
    assert (mz.attack_first, mz.direction_source, mz.direction_checked) == ('br', 'kickoff', True)
    z = PlayerZones.objects.get(parent=mz, player=players[0])
    d, h, sp = z.values['dist'], z.values['hsr'], z.values['spr']
    assert d['total'] == pytest.approx(5 + 5 + 70 + 60 + 25 + 20, abs=0.5) and d['off_pitch'] == pytest.approx(20)            # half-time run left out
    assert sp['total'] == pytest.approx(70) and sp['att'] == pytest.approx(70) and sp['left'] == pytest.approx(70)
    assert h['total'] == pytest.approx(70 + 60) and h['half2'] == pytest.approx(60)
    assert h['att'] == pytest.approx(130)                       # both runs near the goal we attacked
    assert h['right'] == pytest.approx(60)                      # TL side is the attacker's right after the change of ends
    assert h['right_att'] == pytest.approx(60) and h['left_att'] == pytest.approx(70)
    assert h.get('no_gps', 0) == 0 and d['no_gps'] == pytest.approx(25) and z.no_gps_rows == 50
    r = svc.result(mz)
    assert r['team']['hsr']['att'] == 130 and r['players'][0]['name'] == 'P0'


def test_direction_needs_a_check_or_a_hand(match):
    s, venue, players = match
    mz = svc.compute_session(s, fetch=fake_fetch(venue, second_half_kickoff_x=30))       # both kick-offs at the same end?
    assert mz.attack_first == 'br' and not mz.direction_checked
    mz = svc.compute_session(s, attack='bl', fetch=fake_fetch(venue))
    assert (mz.attack_first, mz.direction_source) == ('bl', 'manual')
    mz = svc.compute_session(s, fetch=fake_fetch(venue))                                  # the hand-set direction is kept
    assert mz.attack_first == 'bl'
    mz = svc.compute_session(s, attack='auto', fetch=fake_fetch(venue))
    assert mz.attack_first == 'br'


def test_api_and_errors(make_member, club, match, monkeypatch):
    s, venue, players = match
    _, sc = make_member(club, 'sports_scientist')
    _, coach = make_member(club, 'head_coach')
    monkeypatch.setattr(svc, 'openfield_fetch', lambda c: fake_fetch(venue))
    u = f'/api/clubs/{club.pk}/sessions/{s.pk}/zones/'
    assert sc.get(u).status_code == 404
    r = coach.post(u, {}, format='json')
    assert r.status_code == 200 and r.json()['attack_first'] == 'br'
    assert sc.get(f'/api/clubs/{club.pk}/players/{players[0].pk}/zones/?from=2026-01-01&to=2026-12-31').json()['matches'] == 1
    x = sc.get(f'/api/clubs/{club.pk}/zones/export.xlsx?from=2026-08-01&to=2026-08-31')
    assert x.status_code == 200 and len(x.content) > 1000
    assert r.json()['venue']['issues'] == []
    listed = {x['id']: x['zones'] for x in sc.get(f'/api/clubs/{club.pk}/sessions/').json()}
    assert listed[s.pk] in ('ok', 'check')                 # the sessions list marks the counted match
    v = sc.get(f'/api/clubs/{club.pk}/venues/').json()[0]
    assert v['geometry']['issues'] == []
    assert coach.post(f'/api/clubs/{club.pk}/venues/', {**CORNERS, 'name': 'X'}, format='json').status_code == 403
    Venue.objects.all().update(is_home=False)
    MatchZones.objects.all().delete()
    assert 'Venues' in str(coach.post(u, {}, format='json').json())


def test_pitch_found_from_the_players(match):
    s, venue, players = match
    import random
    rnd = random.Random(1)
    g = venue.geometry()

    def fetch(activity, ath):
        segs = [(0, 10, 30, 34, 0.5), (700, 710, 75, 34, 0.5)]
        t = 20
        while t < 590:                               # players cover the pitch in both halves
            segs.append((t, t + 0.5, rnd.uniform(0, g['length']), rnd.uniform(0, g['width']), 3.0))
            segs.append((t + 700, t + 700.5, rnd.uniform(0, g['length']), rnd.uniform(0, g['width']), 3.0))
            t += 3
        segs.append((300, 301, 5000, 34, 3.0))       # a GPS spike far away
        return stream(venue, segs)
    v, streams = svc.detect_venue(s, fetch=fetch)
    gd = v.geometry()
    assert abs(gd['length'] - g['length']) < 3 and abs(gd['width'] - g['width']) < 3 and abs(gd['angle'] - 90) < 1
    mz = svc.compute_session(s, venue=v, streams=streams)
    assert mz.venue == v and mz.attack_first in ('br', 'bl') and mz.direction_checked


def test_bench_does_not_widen_the_pitch(match):
    s, venue, players = match
    import random
    rnd = random.Random(2)
    g = venue.geometry()

    def fetch(activity, ath):
        i = int(ath[3:])
        segs = []
        t = 0
        while t < 595:
            for h0 in (0, 700):
                if i < 9:                                   # on the pitch all match
                    segs.append((h0 + t, h0 + t + 0.5, rnd.uniform(0, g['length']), rnd.uniform(0, g['width']), 3.5))
                else:                                       # substitutes warming up 8 m behind the touchline
                    segs.append((h0 + t, h0 + t + 0.5, rnd.uniform(20, 80), -8, 1.0))
            t += 3
        return stream(venue, segs)
    v, _ = svc.detect_venue(s, fetch=fetch)
    assert abs(v.geometry()['width'] - g['width']) < 3


def test_rerun_with_old_duplicates(match):
    s, venue, players = match
    for _ in range(2):
        Venue.objects.create(club=s.club, name=f'GPS · {s.name}', **CORNERS)
    v, _ = svc.detect_venue(s, fetch=fake_fetch(venue), streams={p.pk: svc._points(stream(venue, [(t, t + 1, 50 + (t % 40), 10 + (t % 50), 3.0)
                                                                                         for t in range(0, 600, 2)])) for p in players})
    assert Venue.objects.filter(name=f'GPS · {s.name}').count() == 1
