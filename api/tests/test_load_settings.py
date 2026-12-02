from datetime import date

import pytest

from football.services.performance import load_action
from football.services.thresholds import DEFAULT, Thresholds, ThresholdError, clean, for_club

pytestmark = pytest.mark.django_db


def test_club_thresholds_change_the_status():
    loose = Thresholds(reduce_above=1.8, hold_above=1.6)
    args = (1.7, 1.0, 0, date(2026, 8, 1), False, date(2026, 7, 1))
    assert load_action(*args)[0] == 'reduce'
    assert load_action(*args, loose)[0] == 'hold'


def test_clean_keeps_only_overrides_and_checks_order():
    assert clean({'reduce_above': '1.6', 'hold_above': 1.3, 'vmax_pct': '88', 'junk': 5}) == {'reduce_above': 1.6, 'vmax_pct': 88}
    for bad, field in (({'reduce_above': 3}, 'reduce_above'), ({'hold_above': 1.5}, 'hold_above'),
                       ({'build_below': 0.95, 'hold_above': 1.1, 'reduce_above': 1.2}, None)):
        if field is None:
            assert clean(bad)            # 0.95 < 1.1 < 1.2 is fine
            continue
        with pytest.raises(ThresholdError) as e:
            clean(bad)
        assert e.value.field == field


def test_api_read_write_and_rights(make_member, club):
    _, coach = make_member(club, 'head_coach')
    url = f'/api/clubs/{club.pk}/load-settings/'
    data = coach.get(url).data
    assert data['values']['reduce_above'] == DEFAULT.reduce_above and data['limits']['vmax_pct']['max'] == 95
    assert coach.put(url, {'values': {'reduce_above': 1.6}}, format='json').status_code == 403

    _, sc = make_member(club, 'sports_scientist')
    resp = sc.put(url, {'values': {'reduce_above': 1.6, 'vmax_pct': 85}}, format='json')
    assert resp.status_code == 200 and resp.data['changed'] == ['reduce_above', 'vmax_pct']
    club.refresh_from_db()
    assert for_club(club).reduce_above == 1.6 and for_club(club).vmax_share == 0.85
    bad = sc.put(url, {'values': {'hold_above': 1.7}}, format='json')
    assert bad.status_code == 400 and 'hold_above' in bad.data
    assert sc.put(url, {'values': {}}, format='json').data['changed'] == []      # back to defaults


def test_match_colours_and_md1_split():
    assert clean({'md1_minutes': 45, 'pct_green': 90, 'pct_red': 80}) == {'md1_minutes': 45, 'pct_green': 90, 'pct_red': 80}
    with pytest.raises(ThresholdError) as e:
        clean({'pct_green': 88, 'pct_red': 90})
    assert e.value.field == 'pct_red'
    from reports.match import pct_color, GOOD, OK_, LOW
    th = {'pct_green': 90, 'pct_red': 80}
    assert (pct_color(91, th), pct_color(85, th), pct_color(79, th)) == (GOOD, OK_, LOW)
    assert pct_color(91) == OK_          # default 95/85


def test_targets_suggested_from_the_clubs_own_days(make_member, club):
    from datetime import date, datetime, timedelta, timezone as tz
    from clubs.models import Player, Team
    from football.models import PlayerLoad, TrainingSession
    team = Team.objects.create(club=club, name='First', is_own=True)
    players = [Player.objects.create(club=club, full_name=f'P{i}', current_team=team, primary_position='CM') for i in range(5)]
    t0 = datetime(2026, 9, 7, 10, tzinfo=tz.utc)
    def day(k, kind, md, dist, hsr):
        s = TrainingSession.objects.create(club=club, team=team, start=t0 + timedelta(days=k), session_type=kind, md_code=md)
        for p in players:
            PlayerLoad.objects.create(club=club, player=p, training_session=s, provider='of', duration_min=90 if kind == 'match' else 75,
                                      total_distance_m=dist, hsr_distance_m=hsr, sprint_distance_m=hsr // 5, accelerations=20,
                                      decelerations=20, participation='full')
    for w in range(4):
        day(w, 'match', 'MD', 10000, 600)                           # four matches first: the reference
    for w in range(4):
        day(7 * w + 10, 'training', 'MD-3', 7100 + 100 * w, 300)   # their MD-3 is ~72% distance, 50% HSR
    _, sc = make_member(club, 'sports_scientist')
    r = sc.get(f'/api/clubs/{club.pk}/load-settings/suggest/?weeks=8&to=2026-10-12')
    assert r.status_code == 200
    md3 = r.data['targets']['MD-3']
    assert md3['dist'] in (72, 73) and md3['hsr'] == 50 and md3['days'] >= 4
    r = sc.put(f'/api/clubs/{club.pk}/load-settings/', {'values': {'corridor': 8}}, format='json')
    assert r.data['values']['corridor'] == 8 and r.data['md_tolerance'] == 8
