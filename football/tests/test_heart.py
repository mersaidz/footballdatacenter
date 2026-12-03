from datetime import date, datetime, timedelta, timezone

import pytest

from clubs.models import Player, Team
from football.models import PlayerLoad, TrainingSession
from football.services import heart
from metrics.models import MetricDefinition, ProviderMetric
from metrics.presets import install_preset

pytestmark = pytest.mark.django_db
D0 = datetime(2026, 8, 3, 10, tzinfo=timezone.utc)


def test_heart_cost_against_usual(club, make_member):
    team = Team.objects.create(club=club, name='F', is_own=True)
    p = Player.objects.create(club=club, full_name='P', current_team=team)
    for k in range(9):
        s = TrainingSession.objects.create(club=club, team=team, start=D0 + timedelta(days=k), session_type='training')
        ex = 300 + (k % 2) * 10 if k < 8 else 420                 # the last day: same PlayerLoad, much higher heart cost
        PlayerLoad.objects.create(club=club, player=p, training_session=s, provider='of', player_load=500,
                                  extra_metrics={'heart_rate_exertion': ex, 'mean_heart_rate': 140})
    s = TrainingSession.objects.create(club=club, team=team, start=D0 + timedelta(hours=3), session_type='training')
    PlayerLoad.objects.create(club=club, player=p, training_session=s, provider='of', player_load=500,
                              extra_metrics={'heart_rate_exertion': 0})            # no strap worn: ignored
    r = heart.ratio_series(p, today=date(2026, 8, 12))
    assert len(r['points']) == 9 and r['flag'] == 'higher' and r['latest_vs_usual_pct'] >= 30
    _, coach = make_member(club, 'head_coach')
    assert coach.get(f'/api/clubs/{club.pk}/players/{p.pk}/heart/').json()['flag'] == 'higher'


def test_heart_rate_preset(club):
    for slug, name, ut in [('mean_heart_rate', 'Avg Heart Rate', ''), ('max_heart_rate', 'Maximum Heart Rate', ''),
                           ('heart_rate_band7_total_duration', 'Heart Rate Band 7 Total Duration', 'duration'),
                           ('heart_rate_exertion', 'Heart Rate Exertion', '')]:
        ProviderMetric.objects.create(club=club, provider='catapult_openfield', slug=slug, name=name, unit_type=ut, raw={})
    res = install_preset(club, 'heart-rate')
    assert set(res.enabled) == {'mean_heart_rate', 'max_heart_rate', 'heart_rate_band7_total_duration', 'heart_rate_exertion'}
    b7 = MetricDefinition.objects.get(club=club, provider_slug='heart_rate_band7_total_duration')
    assert b7.unit == 'min' and abs(b7.multiplier - 1 / 60) < 1e-9 and b7.zero_is_missing
    assert res.metric_set.metric_keys[0] == 'duration'
