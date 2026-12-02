from datetime import date, timedelta
from urllib.parse import parse_qs, urlparse

import pytest

from clubs.models import Player, Team
from wearables import clients
from wearables import services as svc
from wearables.models import WearableConnection, WearableDaily
from wellness.models import PlayerLink

pytestmark = pytest.mark.django_db


class Resp:
    def __init__(self, data, status=200):
        self.data, self.status_code, self.ok = data, status, status < 400

    def json(self):
        return self.data

    def raise_for_status(self):
        if not self.ok:
            raise RuntimeError(self.status_code)


WHOOP_RECOVERY = [
    {'cycle_id': 1, 'created_at': '2026-11-30T06:10:00.000Z', 'score_state': 'SCORED',
     'score': {'recovery_score': 44, 'resting_heart_rate': 58, 'hrv_rmssd_milli': 41.23, 'spo2_percentage': 96.1, 'skin_temp_celsius': 0.3}},
    {'cycle_id': 2, 'created_at': '2026-12-01T06:05:00.000Z', 'score_state': 'PENDING_SCORE', 'score': None},
]
WHOOP_SLEEP = [
    {'id': 'a', 'end': '2026-11-30T05:50:00.000Z', 'nap': False, 'score_state': 'SCORED',
     'score': {'stage_summary': {'total_light_sleep_time_milli': 3 * 3600000, 'total_rem_sleep_time_milli': 5400000,
                                 'total_slow_wave_sleep_time_milli': 5400000, 'total_awake_time_milli': 1800000},
               'sleep_performance_percentage': 81, 'respiratory_rate': 15.4}},
    {'id': 'b', 'end': '2026-11-30T15:00:00.000Z', 'nap': True, 'score_state': 'SCORED', 'score': {'stage_summary': {}}},
]


@pytest.fixture
def player(club):
    team = Team.objects.create(club=club, name='First', is_own=True)
    return Player.objects.create(club=club, full_name='Ivan', current_team=team)


@pytest.fixture
def keys(settings):
    for p in ('WHOOP', 'OURA'):
        setattr(settings, f'{p}_CLIENT_ID', 'id'); setattr(settings, f'{p}_CLIENT_SECRET', 'sec')
        setattr(settings, f'{p}_REDIRECT_URI', f'http://localhost/api/wearables/{p.lower()}/callback/')


def fake_http(monkeypatch, pages, token=None):
    calls = []

    def get(url, tok, params):
        calls.append((url, dict(params)))
        for key, value in pages.items():
            if url.endswith(key):
                return Resp(value(params) if callable(value) else value)
        return Resp({}, 404)

    def post(url, data):
        calls.append((url, dict(data)))
        return Resp(token or {'access_token': 'A', 'refresh_token': 'R', 'expires_in': 3600, 'scope': 'offline read:recovery'})
    monkeypatch.setattr(clients, '_get', get)
    monkeypatch.setattr(clients, '_post', post)
    return calls


def test_whoop_connect_callback_and_sync(client, keys, player, monkeypatch):
    link, raw = PlayerLink.issue(player)
    calls = fake_http(monkeypatch, {
        'v2/recovery': lambda p: {'records': WHOOP_RECOVERY[:1], 'next_token': 'n1'} if 'nextToken' not in p else {'records': WHOOP_RECOVERY[1:]},
        'v2/activity/sleep': {'records': WHOOP_SLEEP},
    })
    devices = client.get(f'/api/p/{raw}/wearables/').json()['devices']
    assert {d['provider']: d['configured'] for d in devices} == {'whoop': True, 'oura': True}
    url = client.post(f'/api/p/{raw}/wearables/whoop/connect/').json()['url']
    q = parse_qs(urlparse(url).query)
    assert 'offline' in q['scope'][0] and q['redirect_uri'][0].endswith('/whoop/callback/')
    r = client.get(f"/api/wearables/whoop/callback/?code=c&state={q['state'][0]}")
    assert r.status_code == 200
    conn = WearableConnection.objects.get(player=player)
    assert conn.refresh_token == 'R' and conn.access_token == 'A' and conn.last_sync_at
    assert any('nextToken' in c[1] for c in calls)                       # paginated with Whoop's camelCase quirk
    day = WearableDaily.objects.get(player=player)                       # nap skipped, unscored recovery skipped
    assert (day.date, day.recovery_score, day.rhr, float(day.hrv_ms), day.sleep_minutes, day.sleep_score) == (date(2026, 11, 30), 44, 58, 41.2, 360, 81)
    # the state is single use
    assert client.get(f"/api/wearables/whoop/callback/?code=c&state={q['state'][0]}").status_code == 400


def test_expired_token_refreshes_and_reconnect_when_impossible(keys, player, monkeypatch):
    from django.utils import timezone
    conn = WearableConnection.objects.create(club=player.club, player=player, provider='whoop', access_token='old',
                                             refresh_token='R', token_expires=timezone.now() - timedelta(hours=1))
    calls = fake_http(monkeypatch, {'v2/recovery': {'records': []}, 'v2/activity/sleep': {'records': []}},
                      token={'access_token': 'new', 'expires_in': 3600})
    svc.sync(conn)
    conn.refresh_from_db()
    assert conn.access_token == 'new' and conn.refresh_token == 'R' and conn.last_error == ''
    assert calls[0][1]['grant_type'] == 'refresh_token'
    conn.refresh_token, conn.token_expires = '', timezone.now() - timedelta(hours=1)
    conn.save()
    svc.sync(conn)
    conn.refresh_from_db()
    assert conn.last_error == 'reconnect'


def test_oura_nights(keys, player, monkeypatch):
    from django.utils import timezone
    conn = WearableConnection.objects.create(club=player.club, player=player, provider='oura', access_token='A',
                                             token_expires=timezone.now() + timedelta(hours=1))
    fake_http(monkeypatch, {
        'usercollection/sleep': {'data': [{'day': '2026-11-30', 'type': 'long_sleep', 'average_hrv': 62, 'lowest_heart_rate': 48,
                                           'total_sleep_duration': 27000, 'average_breath': 14.2},
                                          {'day': '2026-11-30', 'type': 'rest', 'average_hrv': 20}]},
        'daily_readiness': {'data': [{'day': '2026-11-30', 'score': 78, 'temperature_deviation': -0.12}]},
        'daily_sleep': {'data': [{'day': '2026-11-30', 'score': 85}]},
    })
    assert svc.sync(conn, today=date(2026, 12, 1)) == 1
    d = WearableDaily.objects.get(player=player)
    assert (float(d.hrv_ms), d.rhr, d.sleep_minutes, d.recovery_score, d.sleep_score) == (62.0, 48, 450, 78, 85)


def test_recovery_baseline_and_who_sees_it(make_member, club, player):
    today = date(2026, 12, 1)
    for k in range(10):
        WearableDaily.objects.create(club=club, player=player, provider='whoop', date=today - timedelta(days=10 - k), hrv_ms=60 + (k % 3), rhr=50)
    WearableDaily.objects.create(club=club, player=player, provider='whoop', date=today, hrv_ms=45, rhr=56)
    r = svc.recovery(player, today=today)
    assert r['baseline']['nights'] == 10 and r['latest']['hrv_flag'] == 'low' and r['latest']['fresh']
    _, sc = make_member(club, 'sports_scientist')
    _, coach = make_member(club, 'head_coach')
    assert sc.get(f'/api/clubs/{club.pk}/players/{player.pk}/recovery/').status_code == 200
    assert coach.get(f'/api/clubs/{club.pk}/players/{player.pk}/recovery/').status_code == 403
    assert coach.get(f'/api/clubs/{club.pk}/wearables/').status_code == 403


def test_not_offered_without_keys(client, player):
    link, raw = PlayerLink.issue(player)
    assert not any(d['configured'] for d in client.get(f'/api/p/{raw}/wearables/').json()['devices'])
    assert client.post(f'/api/p/{raw}/wearables/whoop/connect/').status_code == 400
