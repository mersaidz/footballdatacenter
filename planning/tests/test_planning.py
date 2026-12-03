from datetime import datetime, time, timedelta, timezone

import pytest

from clubs.models import Player, Team
from football.models import ActivityPeriod, PeriodLoad, PlayerLoad, TrainingSession
from planning import parse as P
from planning.models import TrainingPlan

pytestmark = pytest.mark.django_db
DAY0 = datetime(2026, 8, 3, 10, tzinfo=timezone.utc)            # a Monday


def u(club, path):
    return f'/api/clubs/{club.pk}/{path}'


# ---------- reading the text ----------

def test_one_line_plans():
    b = P.parse('лёгкий рекавери-бег 60 мин')
    assert len(b) == 1 and b[0].kind == 'running' and b[0].minutes == 60
    b = P.parse('разминка, рондо, 10 на 10 3 серии по 4 мин, стандарты')
    assert [x.kind for x in b] == ['warm_up', 'rondo', 'game', 'set_pieces']
    assert (b[2].fmt, b[2].series, b[2].rep_min, b[2].minutes) == ('10х10', 3, 4.0, 12.0)
    assert [x.part for x in b] == ['warm_up', 'warm_up', 'main', 'main']


def test_plan_conspect():
    text = """Разминочная часть (15 мин): бег ЧСС не более 130 2 мин; квадраты 5х2 10х10м, не более 2-х касаний 10 мин; стретчинг 3 мин
Основная часть: атака ворот 5х5+вратарь 1/2 поля 25 мин
пауза 3 мин
футбол 11х11 4х7 мин пауза 2 мин
Заключительная: бег 2 мин, удары по воротам 2 серии 10 мин
Зал 16.00-16.40 12 станций"""
    b = P.parse(text)
    assert [x.part for x in b] == ['warm_up'] * 3 + ['main'] * 2 + ['final'] * 2 + ['gym']
    assert b[0].hr_max == 130 and b[1].fmt == '5х2' and b[1].area == '10х10 м'
    assert b[3].fmt == '5х5+ВР' and b[3].area == '1/2 поля' and b[3].rest_min == 3
    assert (b[4].fmt, b[4].series, b[4].rep_min, b[4].rest_min, b[4].minutes) == ('11х11', 4, 7.0, 2.0, 34.0)
    assert b[7].kind == 'gym' and b[7].minutes == 40
    assert P.total_minutes(b) == 2 + 10 + 3 + 25 + 34 + 2 + 10


def test_pitch_is_not_a_format_and_na_means_x():
    b = P.parse('разминка потом 8 на 8 на 40х30м 3х5 мин отдых 3 мин потом спринты 6х30м потом заминка 10 мин')
    game = b[1]
    assert (game.fmt, game.area, game.minutes) == ('8х8', '40х30 м', 21.0)
    assert b[2].kind == 'speed' and b[2].fmt == '6×30 м' and not b[2].area
    assert b[-1].part == 'final'


# ---------- API ----------

@pytest.fixture
def team(club):
    return Team.objects.create(club=club, name='First Team', is_own=True)


def test_write_rights_and_week(make_member, club, team):
    _, coach = make_member(club, 'head_coach')
    r = coach.post(u(club, 'plans/'), {'date': '2026-08-05', 'start_time': '10:30', 'kind': 'training', 'md_code': 'MD-3',
                                        'load': 'medium', 'text': 'разминка, рондо 5х2, 8х8 40х30м 3х5 мин, удары 10 мин',
                                        'notes': 'для штаба', 'player_note': 'форма белая'}, format='json')
    assert r.status_code == 201, r.data
    assert [b['kind'] for b in r.data['blocks']] == ['warm_up', 'rondo', 'game', 'shooting'] and r.data['planned_minutes'] == 25
    week = coach.get(u(club, 'plans/?from=2026-08-03')).data
    assert week['to'] == '2026-08-09' and len(week['plans']) == 1 and week['can_edit']
    _, physio = make_member(club, 'physio')
    assert physio.get(u(club, 'plans/?from=2026-08-03')).status_code == 200
    assert physio.post(u(club, 'plans/'), {'date': '2026-08-06'}, format='json').status_code == 403
    assert physio.post(u(club, 'plans/parse/'), {'text': '8х8'}, format='json').data['blocks'][0]['fmt'] == '8х8'
    pid = r.data['id']
    r = coach.put(u(club, f'plans/{pid}/'), {'text': 'рекавери-бег 40 мин'}, format='json')
    assert r.data['planned_minutes'] == 40 and r.data['notes'] == 'для штаба'
    assert coach.post(u(club, 'plans/'), {'date': '2026-08-05', 'start_time': '10:30'}, format='json').status_code == 400


def test_copy_week_and_player_schedule(make_member, club, team):
    _, coach = make_member(club, 'head_coach')
    for d, text in (('2026-08-03', 'рекавери 40 мин'), ('2026-08-05', '8х8 3х5 мин')):
        coach.post(u(club, 'plans/'), {'date': d, 'text': text, 'player_note': 'сбор 9:30'}, format='json')
    assert coach.post(u(club, 'plans/copy-week/'), {'from': '2026-08-03', 'to': '2026-08-10'}, format='json').data['copied'] == 2
    assert coach.post(u(club, 'plans/copy-week/'), {'from': '2026-08-03', 'to': '2026-08-10'}, format='json').data['copied'] == 0
    from planning.services import schedule_for_player
    from datetime import date
    p = Player.objects.create(club=club, full_name='Steady Eddie', current_team=team)
    sched = schedule_for_player(p, date(2026, 8, 10))
    assert [s['date'] for s in sched] == ['2026-08-10', '2026-08-12'] and sched[0]['note'] == 'сбор 9:30'
    assert 'text' not in sched[0] and 'notes' not in sched[0]          # players never see the staff's plan


def test_plan_against_fact_and_library(make_member, club, team):
    players = [Player.objects.create(club=club, full_name=f'P{i}', current_team=team) for i in range(6)]
    def session(day, kind, md, dist, mins=70):
        s = TrainingSession.objects.create(club=club, team=team, start=day, end=day + timedelta(minutes=mins), session_type=kind, md_code=md)
        for p in players:
            PlayerLoad.objects.create(club=club, player=p, training_session=s, provider='catapult_openfield', duration_min=mins,
                                      total_distance_m=dist, hsr_distance_m=dist // 20, participation='full')
        return s
    # history: four matches of 10 km and four MD-3s of 5 km
    for k in range(4):
        session(DAY0 + timedelta(days=7 * k), 'match', 'MD', 10000, 90)
        session(DAY0 + timedelta(days=7 * k + 3), 'training', 'MD-3', 5000)
    day = DAY0 + timedelta(days=31)
    s = session(day, 'training', 'MD-3', 8000, 80)
    rondo = ActivityPeriod.objects.create(club=club, training_session=s, provider='of', external_id='a', name='Rondo 5v2',
                                          start=day, end=day + timedelta(minutes=12), role='drill')
    ssg = ActivityPeriod.objects.create(club=club, training_session=s, provider='of', external_id='b', name='SSG 8v8',
                                        start=day + timedelta(minutes=15), end=day + timedelta(minutes=35), role='drill')
    for p in players:
        PeriodLoad.objects.create(club=club, player=p, period=rondo, provider='of', duration_min=12, total_distance_m=900)
        PeriodLoad.objects.create(club=club, player=p, period=ssg, provider='of', duration_min=20, total_distance_m=2400,
                                  hsr_distance_m=200)
    _, coach = make_member(club, 'head_coach')
    r = coach.post(u(club, 'plans/'), {'date': day.date().isoformat(), 'load': 'medium', 'md_code': 'MD-3',
                                        'text': 'рондо 5х2 10 мин, 8х8 40х30м 4х5 мин'}, format='json')
    f = r.data['fact']
    m, d = f['day']['vs_match'], f['day']['vs_md']
    assert m['ready'] and m['pct'] == 80 and m['target'] == 75 and m['verdict'] == 'in'      # 8 km of a 10 km match, MD-3 aims at 75 ±10
    hsr = m['measures']['hsr']
    assert (hsr['pct'], hsr['target'], hsr['verdict'], hsr['in']) == (80, 70, 'in', 6) and m['measures']['spr']['verdict'] is None
    assert (m['in'], m['players']) == (6, 6)
    assert d['ready'] and d['sessions'] == 4 and d['change'] == 60 and d['verdict'] == 'higher'
    assert d['measures']['hsr'] == {'change': 60, 'verdict': 'higher'}
    assert f['load'] == 'max' and f['verdict'] == 'higher'
    assert [b['period']['name'] for b in f['blocks']] == ['Rondo 5v2', 'SSG 8v8']
    assert f['blocks'][1]['period']['m_min'] == 120
    lib = coach.get(u(club, 'plans/library/')).data['drills']
    game = next(x for x in lib if x['fmt'] == '8х8')
    assert game['area'] == '40х30 м' and game['m_min'] == 120 and game['measured'] == 1
    season = coach.get(u(club, 'plans/season/')).data
    assert season['plans'] == 1 and season['by_load'] == {'medium': 1} and season['with_fact'] == 1


def test_judgement_waits_for_four_of_each(club, team):
    from football.services.day_load import compare
    p = Player.objects.create(club=club, full_name='P', current_team=team)
    for k in range(2):
        s = TrainingSession.objects.create(club=club, team=team, start=DAY0 + timedelta(days=k), session_type='match' if k == 0 else 'training',
                                           md_code='MD' if k == 0 else 'MD-3')
        PlayerLoad.objects.create(club=club, player=p, training_session=s, provider='of', duration_min=90 if k == 0 else 70,
                                  total_distance_m=10000 if k == 0 else 5000, participation='full')
    s = TrainingSession.objects.create(club=club, team=team, start=DAY0 + timedelta(days=7), session_type='training', md_code='MD-3')
    PlayerLoad.objects.create(club=club, player=p, training_session=s, provider='of', duration_min=70, total_distance_m=7000, participation='full')
    j = compare(s)
    assert not j['vs_match']['ready'] and j['vs_match']['matches'] == 1 and j['vs_match']['verdict'] is None
    assert not j['vs_md']['ready'] and j['vs_md']['sessions'] == 1 and j['load'] is None



def test_unnamed_periods_matched_on_time_and_length(club, team):
    from datetime import datetime, timedelta, timezone as tz
    from planning.services import match_blocks
    from types import SimpleNamespace as N
    t0 = datetime(2026, 8, 5, 10, tzinfo=tz.utc)
    cut = [('', 0, 15), ('Period 2', 15, 12), ('3', 30, 20), ('', 52, 10)]      # a club that only splits the session
    periods = [N(name=n, start=t0 + timedelta(minutes=a), end=t0 + timedelta(minutes=a + d)) for n, a, d in cut]
    blocks = P.parse('Разминка 15 мин: бег, рондо 15 мин\nОсновная: 6х6 3х4 мин пауза 1 мин, 8х8 20 мин\nЗаключительная: удары 10 мин')
    got = {blocks[i].title: [periods.index(p) for p in ps] for i, ps in match_blocks(blocks, periods).items()}
    assert got == {'Рондо': [0], 'Игра 6х6': [1], 'Игра 8х8': [2], 'Удары': [3]}


@pytest.mark.parametrize('named', [True, False])
def test_md4_groups_apart_drill_cut_in_two_and_runs_between_series(named):
    """Aug 12 MD-4 as OpenField recorded it: lines working apart, a build-up cut by a break, game series with runs between."""
    from datetime import datetime, timedelta, timezone as tz
    from types import SimpleNamespace as N
    from planning.services import match_blocks
    t0 = datetime(2026, 8, 12, 10, tzinfo=tz.utc)
    cut = [('Running', 0, 3), ('Warmup_Ball', 3, 9), ('Acelaration drill', 13, 2), ('Intersectorial_Midfield', 19, 13),
           ('Intersectorial_Defense', 19, 12), ('Buildup_2ndphase_4+4+3v4+4+2', 37, 12), ('Buildup_2ndphase_4+4+3v4+4+2', 53, 3),
           ('Game_10v10+gks', 57, 6), ('VAM 70%', 63, 2), ('Game_10v10+gks', 66, 7), ('VAM 70%', 73, 2), ('Game_10v10+gks', 77, 7)]
    periods = [N(name=n if named else '', start=t0 + timedelta(minutes=a), end=t0 + timedelta(minutes=a + d)) for n, a, d in cut]
    blocks = P.parse("""Разминка: бег 3 мин, разминка с мячом 10 мин, ускорения 2 мин
Основная: работа по линиям 12 мин (защита отдельно, полузащита и атака отдельно)
построение атаки 2-я фаза с завершением 4+4+3 против 4+4+2 средняя треть 15 мин
игра 10х10+ВР 2/3 поля 3х7 мин, между сериями бег 70% ВАМ 2 мин
Заключительная: заминка 5 мин""")
    assert blocks[3].title == 'Работа по линиям' and blocks[4].fmt == '4+4+3х4+4+2' and blocks[4].area == 'средняя треть'
    assert (blocks[6].part, blocks[6].series, blocks[6].minutes) == ('main', 2, 4.0)       # the runs between the 3 series
    got = {i: [periods.index(p) for p in ps] for i, ps in match_blocks(blocks, periods).items()}
    assert got == {0: [0], 1: [1], 2: [2], 3: [3, 4], 4: [5, 6], 5: [7, 9, 11], 6: [8, 10]}


def test_md4_is_judged_on_intensity_not_only_distance(club, team):
    """A strength day: distance in its corridor, but no accelerations — the day is not as planned."""
    from football.services.day_load import compare
    players = [Player.objects.create(club=club, full_name=f'P{i}', current_team=team) for i in range(5)]
    def session(day, kind, md, dist, hsr, spr, acc, mins):
        s = TrainingSession.objects.create(club=club, team=team, start=DAY0 + timedelta(days=day), session_type=kind, md_code=md)
        for p in players:
            PlayerLoad.objects.create(club=club, player=p, training_session=s, provider='of', duration_min=mins, total_distance_m=dist,
                                      hsr_distance_m=hsr, sprint_distance_m=spr, accelerations=acc, decelerations=acc,
                                      participation='full')
        return s
    for k in range(4):
        session(7 * k, 'match', 'MD', 10000, 800, 200, 50, 90)
    s = session(30, 'training', 'MD-4', 6000, 320, 60, 10, 75)          # 60% distance, 40% HSR, 30% sprint, 20% acc+dec
    m = compare(s)['vs_match']
    assert {k: v['verdict'] for k, v in m['measures'].items()} == {'dist': 'in', 'hsr': 'in', 'spr': 'in', 'ad': 'below'}
    assert m['measures']['ad']['below'] == 5                     # every player short of accelerations


def test_whole_day_per_player_rehab_apart_topup_and_no_gps(make_member, club, team):
    """Early rehab group, main session, a top-up for three; yoga in the plan is never looked for in OpenField."""
    from football.models import PlayerAvailability
    from football.services.day_load import judge_day
    cbs = [Player.objects.create(club=club, full_name=f'CB{i}', current_team=team, primary_position='CB') for i in range(4)]
    ws = [Player.objects.create(club=club, full_name=f'W{i}', current_team=team, primary_position='W') for i in range(4)]
    hurt = Player.objects.create(club=club, full_name='Hurt', current_team=team, primary_position='CM')
    def load(s, p, dist, hsr, mins, spr=None, acc=30, part='full'):
        PlayerLoad.objects.create(club=club, player=p, training_session=s, provider='of', duration_min=mins, total_distance_m=dist,
                                  hsr_distance_m=hsr, sprint_distance_m=hsr // 4 if spr is None else spr, accelerations=acc,
                                  decelerations=acc, participation=part)
    for k in range(4):                                     # matches: centre-backs 10 km / 300 m HSR, wingers 11 km / 900 m
        m = TrainingSession.objects.create(club=club, team=team, start=DAY0 + timedelta(days=7 * k), session_type='match', md_code='MD')
        for p in cbs:
            load(m, p, 10000, 300, 90)
        for p in ws:
            load(m, p, 11000, 900, 90)
    day = DAY0 + timedelta(days=31)
    PlayerAvailability.objects.create(club=club, player=hurt, status='modified', reason='injury', start_date=day.date() - timedelta(3))
    rehab = TrainingSession.objects.create(club=club, team=team, start=day - timedelta(hours=2), end=day - timedelta(hours=1, minutes=20),
                                           session_type='training', md_code='MD-3')
    load(rehab, hurt, 3000, 50, 40)
    main = TrainingSession.objects.create(club=club, team=team, start=day, end=day + timedelta(minutes=80), session_type='training', md_code='MD-3')
    for p in cbs:
        load(main, p, 7500, 210, 80, spr=38, acc=21)       # 75% / 70% / 50% / 70% of a centre-back's match: his corridor
    for p in ws:
        load(main, p, 7500, 210, 80, spr=38, acc=21)       # the same metres are only 23% of a winger's HSR: below
    top = TrainingSession.objects.create(club=club, team=team, start=day + timedelta(minutes=95), end=day + timedelta(minutes=105),
                                         session_type='training', md_code='MD-3')
    for p in ws[:2]:
        load(top, p, 800, 420, 10, spr=80, acc=0)          # two wingers topped up with speed work: added to their day
    j = judge_day(team, day.date(), 'MD-3')
    v = j['vs_match']
    assert [r['name'] for r in j['individual']] == ['Hurt'] and v['players'] == 8
    by = {p['name']: dict((k, vv) for k, _pct, vv in p['off']) for p in v['off_players']}
    assert 'CB0' not in by and by['W2']['hsr'] == 'below' and 'W0' not in by       # W0's top-up put his HSR back in the corridor
    assert v['by_line']['def']['in'] == 4 and len(j['sessions']) == 3
    _, coach = make_member(club, 'head_coach')
    r = coach.post(u(club, 'plans/'), {'date': day.date().isoformat(), 'md_code': 'MD-3',
                                        'text': 'Утро: йога 20 мин\nОсновная: игра 10х10 80 мин'}, format='json')
    f = r.data['fact']
    assert f['blocks'][0]['no_gps'] and f['blocks'][0]['period'] is None and f['planned_minutes'] == 80
    assert f['session']['id'] == main.pk and f['minutes'] == 90            # main 80 + top-up 10; the rehab group is not the team's


def test_export_the_plan_to_excel(make_member, club, team):
    from io import BytesIO
    from openpyxl import load_workbook
    _, coach = make_member(club, 'head_coach')
    coach.post(u(club, 'plans/'), {'date': '2026-08-05', 'md_code': 'MD-3', 'load': 'high', 'notes': 'для штаба',
                                    'text': 'Разминка: рондо 10 мин\nОсновная: 8х8 40х30м 3х5 мин\nЗал 16.00-16.40'}, format='json')
    coach.post(u(club, 'plans/'), {'date': '2026-08-09', 'kind': 'rest'}, format='json')
    r = coach.get(u(club, 'plans/export.xlsx?from=2026-08-01&to=2026-08-31'))
    assert r.status_code == 200 and 'plan-2026-08-01-2026-08-31.xlsx' in r['Content-Disposition']
    wb = load_workbook(BytesIO(r.content))
    days, drills, months = wb.worksheets
    assert days['C4'].value == 'MD-3' and days['K4'].value.startswith('Разминка') and days['L4'].value == 25 and days['D5'].value == 'Выходной'
    assert [drills.cell(row=i, column=4).value for i in range(2, 5)] == ['Рондо', 'Игра 8х8', 'Зал']
    assert drills['M4'].value == 'без GPS'
    assert months['A2'].value == '2026-08' and months['E2'].value == 1
    assert coach.get(u(club, 'plans/export.xlsx?from=2026-08-01&to=2028-01-01')).status_code == 400


def test_unmarked_rehab_group_before_the_main_session(make_member, club, team):
    """Morning rehab for two nobody marked injured, the team an hour later, one plan: the plan is the team's session."""
    from football.services.day_load import judge_day
    squad = [Player.objects.create(club=club, full_name=f'P{i}', current_team=team, primary_position='CM') for i in range(10)]
    def load(s, p, dist, mins):
        PlayerLoad.objects.create(club=club, player=p, training_session=s, provider='of', duration_min=mins, total_distance_m=dist,
                                  hsr_distance_m=dist // 30, sprint_distance_m=dist // 120, accelerations=20, decelerations=20)
    m = TrainingSession.objects.create(club=club, team=team, start=DAY0, session_type='match', md_code='MD')
    for p in squad:
        load(m, p, 10000, 90)
    day = DAY0 + timedelta(days=4)
    rehab = TrainingSession.objects.create(club=club, team=team, start=day, end=day + timedelta(minutes=40), session_type='training')
    for p in squad[:2]:
        load(rehab, p, 2500, 40)
    main = TrainingSession.objects.create(club=club, team=team, start=day + timedelta(hours=1, minutes=40),
                                          end=day + timedelta(hours=3), session_type='training', md_code='MD-3')
    for p in squad[2:]:
        load(main, p, 6000, 80)
    j = judge_day(team, day.date(), 'MD-3')
    assert sorted(r['name'] for r in j['individual']) == ['P0', 'P1'] and j['individual'][0]['why'] == 'separate'
    assert j['vs_match']['players'] == 8
    _, coach = make_member(club, 'head_coach')
    f = coach.post(u(club, 'plans/'), {'date': day.date().isoformat(), 'md_code': 'MD-3', 'text': 'Основная: игра 8х8 80 мин'},
                   format='json').data['fact']
    assert f['session']['id'] == main.pk and f['minutes'] == 80
    assert coach.get(u(club, f'plans/?from={day.date()}&to={day.date()}')).status_code == 200
