from datetime import date, datetime, timedelta, timezone

import pytest

from clubs.models import Player, Team
from football.models import PlayerAvailability, PlayerLoad, TrainingSession
from medical import services as svc
from medical.models import Injury

pytestmark = pytest.mark.django_db
D0 = datetime(2026, 8, 3, 10, tzinfo=timezone.utc)


def u(club, path):
    return f'/api/clubs/{club.pk}/{path}'


@pytest.fixture
def squad(club):
    team = Team.objects.create(club=club, name='First Team', is_own=True)
    return [Player.objects.create(club=club, full_name=f'P{i}', current_team=team) for i in range(4)], team


def sessions(club, team, players, days, kind='training', mins=90, dist=6000, hsr=300):
    for k in days:
        s = TrainingSession.objects.create(club=club, team=team, start=D0 + timedelta(days=k), session_type=kind)
        for p in players:
            PlayerLoad.objects.create(club=club, player=p, training_session=s, provider='of', duration_min=mins,
                                      total_distance_m=dist, hsr_distance_m=hsr, participation='full')


INJ = {'date': '2026-08-20', 'context': 'match', 'body_region': 'thigh', 'side': 'right', 'tissue': 'muscle_tendon',
       'pathology': 'muscle_injury', 'onset': 'acute', 'mechanism': 'non_contact', 'diagnosis': 'BF grade 2',
       'notes': 'MRI 21.08', 'new_status': 'unavailable', 'new_expected_return': '2026-09-10'}


def test_who_sees_what(make_member, club, squad):
    players, _ = squad
    _, doc = make_member(club, 'doctor')
    _, coach = make_member(club, 'head_coach')
    _, scout = make_member(club, 'scout')
    r = doc.post(u(club, 'injuries/'), {**INJ, 'player': players[0].pk}, format='json')
    assert r.status_code == 201, r.data
    assert r.data['status'] == 'unavailable' and r.data['expected_return'] == '2026-09-10' and r.data['diagnosis'] == 'BF grade 2'
    ep = PlayerAvailability.objects.get(player=players[0])
    assert ep.injury_id == r.data['id'] and ep.reason == 'injury' and ep.status == 'unavailable'

    row = coach.get(u(club, 'injuries/')).data['results'][0]
    assert (row['body_region'], row['side'], row['tissue'], row['status']) == ('thigh', 'right', 'muscle_tendon', 'unavailable')
    for secret in ('diagnosis', 'notes', 'mechanism', 'pathology', 'load_before'):
        assert secret not in row
    assert coach.post(u(club, 'injuries/'), {**INJ, 'player': players[1].pk}, format='json').status_code == 403
    assert scout.get(u(club, 'injuries/')).status_code == 403
    s = coach.get(u(club, 'injuries/summary/?from=2026-08-01&to=2026-08-31')).data
    assert s['injuries'] == 1 and 'by_mechanism' not in s
    assert 'by_mechanism' in doc.get(u(club, 'injuries/summary/?from=2026-08-01&to=2026-08-31')).data


def test_pathology_must_fit_tissue(make_member, club, squad):
    players, _ = squad
    _, doc = make_member(club, 'physio')
    r = doc.post(u(club, 'injuries/'), {**INJ, 'player': players[0].pk, 'tissue': 'bone'}, format='json')
    assert r.status_code == 400 and 'pathology' in r.data


def test_one_injury_across_episodes_and_return(make_member, club, squad):
    players, _ = squad
    p = players[0]
    _, doc = make_member(club, 'doctor')
    iid = doc.post(u(club, 'injuries/'), {**INJ, 'player': p.pk}, format='json').data['id']
    # out → modified training through the old availability dialog stays the same injury
    r = doc.post(u(club, 'availability/'), {'player': p.pk, 'status': 'modified', 'reason': 'injury', 'start_date': '2026-09-01'}, format='json')
    assert r.status_code == 201 and r.data['injury'] == iid
    assert PlayerAvailability.objects.filter(player=p, actual_return__isnull=True).count() == 1
    # "back" on the open episode ends the injury: 20.08 → 08.09 = 19 days, moderate
    doc.patch(u(club, f'availability/{r.data["id"]}/'), {'actual_return': '2026-09-08'}, format='json')
    inj = Injury.objects.get(pk=iid)
    assert inj.return_date == date(2026, 9, 8) and inj.days_lost == 19 and svc.severity(inj.days_lost) == 'moderate'


def test_return_through_the_injury_closes_episodes(make_member, club, squad):
    players, _ = squad
    _, doc = make_member(club, 'doctor')
    iid = doc.post(u(club, 'injuries/'), {**INJ, 'player': players[0].pk}, format='json').data['id']
    r = doc.patch(u(club, f'injuries/{iid}/'), {'return_date': '2026-08-24'}, format='json')
    assert r.data['days_lost'] == 4 and r.data['severity'] == 'minor' and r.data['status'] == 'available'
    assert not PlayerAvailability.objects.filter(player=players[0], actual_return__isnull=True).exists()


def test_incidence_and_burden(club, squad):
    players, team = squad
    sessions(club, team, players, range(0, 20), mins=90)                    # 20 sessions × 4 players × 1.5 h = 120 h
    sessions(club, team, players, [21, 28], kind='match', mins=90)          # 2 matches × 4 × 1.5 = 12 h
    Injury.objects.create(club=club, player=players[0], date=date(2026, 8, 30), context='match', body_region='thigh',
                          tissue='muscle_tendon', return_date=date(2026, 9, 9))       # 10 days
    Injury.objects.create(club=club, player=players[1], date=date(2026, 8, 10), context='training', body_region='ankle',
                          tissue='ligament_joint', return_date=date(2026, 8, 10))     # no time loss
    s = svc.summary(club, date(2026, 8, 1), date(2026, 8, 31), medical=True, today=date(2026, 9, 20))
    assert s['exposure'] == {'match_h': 12.0, 'training_h': 120.0, 'total_h': 132.0}
    assert s['injuries'] == 2 and s['time_loss'] == 1
    assert s['days_lost'] == 2                                  # only the days inside August count: 30 and 31
    assert s['incidence'] == round(1 / 132 * 1000, 1) and s['incidence_match'] == round(1 / 12 * 1000, 1)
    assert s['incidence_training'] == 0.0
    assert s['by_severity'] == {'moderate': 1, 'no_time_loss': 1}
    assert s['by_region'][0]['region'] == 'thigh'


def test_load_before(club, squad):
    players, team = squad
    p = players[0]
    sessions(club, team, [p], range(0, 28, 2), dist=6000, hsr=300)          # usual: ~3.5 sessions a week
    sessions(club, team, [p], range(28, 35), dist=6000, hsr=600)            # last week: every day, double HSR
    inj = Injury.objects.create(club=club, player=p, date=(D0 + timedelta(days=35)).date(), context='training',
                                body_region='thigh', tissue='muscle_tendon')
    lb = svc.load_before(inj)
    assert lb['sessions_7d'] == 7 and lb['enough_history'] and lb['hsr_ratio'] > 2
