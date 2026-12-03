from datetime import date, datetime, timedelta, timezone

import pytest

from clubs.models import Player, Team
from director import services as svc
from football.models import PlayerAvailability, PlayerLoad, TrainingSession
from medical.models import Injury

pytestmark = pytest.mark.django_db
D0 = datetime(2026, 8, 3, 10, tzinfo=timezone.utc)


@pytest.fixture
def squad(club):
    team = Team.objects.create(club=club, name='First', is_own=True)
    ps = [Player.objects.create(club=club, full_name=f'P{i}', current_team=team, date_of_birth=date(2000 + i, 5, 1)) for i in range(8)]
    for k in range(4):                                         # four games: P0–P5 play 90, P6 plays 10, P7 never
        s = TrainingSession.objects.create(club=club, team=team, start=D0 + timedelta(days=7 * k), session_type='match', md_code='MD')
        for i, p in enumerate(ps[:7]):
            PlayerLoad.objects.create(club=club, player=p, training_session=s, provider='of', duration_min=90 if i < 6 else 10,
                                      total_distance_m=10000, hsr_distance_m=800 if i < 6 else 100)
        t = TrainingSession.objects.create(club=club, team=team, start=D0 + timedelta(days=7 * k + 2), session_type='training', md_code='MD-4')
        for p in ps:
            PlayerLoad.objects.create(club=club, player=p, training_session=t, provider='of', duration_min=70, total_distance_m=6000, hsr_distance_m=300)
    return team, ps


def test_minutes_u21_and_low_minutes_hsr(club, squad):
    team, ps = squad
    d = svc.overview(club, date(2026, 1, 1), date(2026, 12, 31), today=date(2026, 9, 1))
    m = d['minutes']
    assert m['games'] == 4 and m['possible'] == 360
    by = {r['name']: r for r in m['players']}
    assert by['P0']['share'] == 100 and by['P6']['share'] == 11 and by['P7']['apps'] == 0
    assert by['P7']['u21'] and not by['P0']['u21']                 # born 2007 → 19 on 1 January 2026
    assert by['P6']['hsr_vs_starters'] < 50                          # plays little and does not make up the running
    assert d['recent_to'] == '2026-08-26'                            # windows end at the last recorded day


def test_squad_injuries_and_games_missed(club, squad):
    team, ps = squad
    inj = Injury.objects.create(club=club, player=ps[0], date=date(2026, 8, 5), context='training', body_region='thigh',
                                tissue='muscle_tendon', diagnosis='secret', return_date=date(2026, 8, 20))
    PlayerAvailability.objects.create(club=club, player=ps[1], status='unavailable', reason='injury', start_date=date(2026, 8, 25),
                                      expected_return=date(2026, 9, 30), diagnosis='secret too')
    d = svc.overview(club, date(2026, 1, 1), date(2026, 12, 31), today=date(2026, 9, 1))
    assert [r['name'] for r in d['squad']['out']] == ['P1']
    gm = d['injuries']['games_missed']
    assert gm[0]['name'] == 'P0' and gm[0]['games'] == 2 and gm[0]['key']   # games on 10.08 and 17.08
    assert 'secret' not in str(d)                                            # no diagnosis anywhere


def test_access_and_pdf(make_member, club, squad):
    _, director = make_member(club, 'sporting_director')
    _, scout = make_member(club, 'scout')
    assert director.get(f'/api/clubs/{club.pk}/director/').status_code == 200
    r = director.get(f'/api/clubs/{club.pk}/reports/director.pdf?from=2026-08-01&to=2026-08-31&lang=ru')
    assert r.status_code == 200 and r.content[:4] == b'%PDF'
    assert scout.get(f'/api/clubs/{club.pk}/director/').status_code == 403
