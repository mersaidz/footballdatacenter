"""
Match report, physical part first (GPS is in the cloud an hour after the final whistle) and a
football part that fills in when IMPECT / Wyscout deliver, usually the next day: the same report,
downloaded again, then has both.

  Page 1: the team against its usual match, every player against his own usual match (per 90).
  Page 2: first half against second half, per player, and the football part (or when it will come).
"""
from __future__ import annotations

import base64
import io
from collections import defaultdict
from statistics import mean

from django.utils import timezone

from football.models import ActivityPeriod, PeriodLoad, PlayerLoad, TrainingSession
from football.services import performance as perf

from .daily import ACCENT, INK, LINE, MUTED, _fonts
from .texts import Words

M = {
    'ru': {
        'fb_pass_short': 'Передачи',
        'fb_demo': 'Демо: футбольная часть взята из матча IMPECT open data ({m}) и привязана к тестовым игрокам. С реальным клубом сюда попадёт этот же матч.',
        'fb_xg': 'xG',
        'fb_shots': 'Удары',
        'fb_packing': 'Packing',
        'fb_pass': 'Точность передач',
        'fb_wins': 'Отборы',
        'fb_losses': 'Потери',
        'fb_ground': 'Единоборства на земле',
        'fb_aerial': 'Верховые единоборства',
        'fb_shotmap': 'Удары: {n}, голы: {g}. Размер круга — xG.',
        'fb_players': 'Игроки с мячом и без',
        'fb_players_hint': 'Футбольные показатели за матч и рядом GPS этого же игрока: видно, кто много бегал, но мало давал команде с мячом, и наоборот.',
        'fb_source': 'Событийные данные: {p}. Packing — сколько соперников обыграно передачами и ведениями.',
        'c_mmin': 'м/мин 1→2',
        'c_hsrmin': 'HSR/мин',
        'c_admin': 'Уск.+торм./мин',
        'c_plmin': 'PlayerLoad/мин',
        'usual_short': 'обычно {v}',
        'm_dist': 'м/мин',
        'm_hsr': 'HSR/мин',
        'm_ad': 'Уск.+торм./мин',
        'm_pl': 'PL/мин',
        'halves_hint3': 'Второй тайм против первого по четырём показателям: метры, HSR, ускорения и торможения, PlayerLoad (всё в минуту). Каждый сравниваем с тем, как обычно меняется этот игрок (3+ прошлых матча). Итог «хуже обычного» — только если хуже сразу два показателя и больше: так тактика и случайность реже выглядят как усталость.',
        'season': 'Сезон',
        'season_count': 'Матчей за последние 12 месяцев: {n} (официальных {o}, товарищеских {f}).',
        'usual_official': '«Обычный матч» считаем по официальным матчам.',
        'usual_all': '«Обычный матч» считаем по всем матчам.',
        'this_match': 'этот матч',
        'official': 'официальные',
        'friendlies': 'товарищеские',
        'ranks': 'Этот матч среди {n}: дистанция {d}-я, HSR {h}-я, спринт {s}-я, рывки и торможения {a}-я.',
        'last_n': 'Последние {n} матчей',
        'usual_val': 'обычно {v}',
        'c_date': 'Дата',
        'c_match': 'Матч',
        'c_n90': 'Игроков 90′',
        'c_top': 'Макс. скорость',
        'avg': 'Обычно (без этого матча)',
        'c_usual90': 'обычно на 90',
        'c_usual': 'Обычно',
        'c_hdrop': 'HSR, разница',
        'c_husual': 'HSR обычно',
        'c_verdict': 'Итог',
        'v_worse': 'хуже обычного',
        'v_usual': 'как обычно',
        'v_better': 'лучше обычного',
        'v_no_history': 'мало матчей',
        'v_no_history_drop': 'заметное падение (мало матчей)',
        'team_usual': 'Обычно у команды {u}.',
        'worse_list': 'Хуже своего обычного: {names}.',
        'better_list': 'Лучше своего обычного: {names}.',
        'halves_hint2': 'Второй тайм сравниваем с первым, а итог — с тем, как обычно меняется именно этот игрок (по его прошлым матчам, нужно 3+). Красный: хуже его обычного на 8+ п.п. по дистанции или на 20+ по HSR.',
        'title': 'Отчёт по матчу', 'team': 'Команда', 'vs_usual': 'к обычному матчу', 'no_ref': 'нет прошлых матчей для сравнения',
        'k_dist': 'Дистанция на игрока', 'k_hsr': 'HSR на игрока', 'k_spr': 'Спринт на игрока', 'k_accdec': 'Рывки и торможения',
        'k_top': 'Макс. скорость', 'k_full': 'по {n} игрокам, сыгравшим весь матч',
        'players': 'Игроки', 'players_hint': '% — к его собственному обычному матчу в пересчёте на 90 минут. Зелёный: {pg}% и выше, жёлтый: {pr}–{pg}%, красный: ниже {pr}%.',
        'c_no': '№', 'c_player': 'Игрок', 'c_pos': 'Поз.', 'c_min': 'Мин', 'c_dist': 'Дист., м', 'c_hsr': 'HSR, м', 'c_spr': 'Спринт, м',
        'c_ad': 'Уск.+торм.', 'c_vmax': 'Vmax, км/ч', 'c_pl': 'PlayerLoad',
        'halves': 'Первый и второй тайм', 'halves_hint': 'Метры в минуту и HSR в минуту. Падение больше 10% во втором тайме — повод посмотреть на готовность игрока.',
        'c_h1': '1-й тайм, м/мин', 'c_h2': '2-й тайм, м/мин', 'c_drop': 'Разница', 'c_hs1': 'HSR 1-й, м/мин', 'c_hs2': 'HSR 2-й, м/мин',
        'team_drop': 'Команда во втором тайме: {d} м/мин ({p}), HSR {h}.',
        'no_halves': 'В этой сессии нет разметки таймов в OpenField.',
        'football': 'С мячом (IMPECT / Wyscout)',
        'football_wait': 'Событийные данные (удары, xG, передачи, отборы) обычно приходят на следующий день после матча. Скачайте этот отчёт снова завтра, и в нём появится эта часть.',
        'keepers': 'Вратари', 'gk_note': 'У вратарей сравниваем PlayerLoad, а не дистанцию.',
        'sub': 'вышел на замену', 'short': 'меньше 30 мин: без сравнения',
        'source': 'GPS: Catapult OpenField', 'top_by': '{name}, {v} км/ч',
    },
    'en': {
        'fb_pass_short': 'Passes',
        'fb_demo': 'Demo: the football part comes from an IMPECT open-data match ({m}) linked to the test players. With a real club this is the same match.',
        'fb_xg': 'xG',
        'fb_shots': 'Shots',
        'fb_packing': 'Packing',
        'fb_pass': 'Pass accuracy',
        'fb_wins': 'Ball wins',
        'fb_losses': 'Ball losses',
        'fb_ground': 'Ground duels',
        'fb_aerial': 'Aerial duels',
        'fb_shotmap': 'Shots: {n}, goals: {g}. Circle size is xG.',
        'fb_players': 'Players on and off the ball',
        'fb_players_hint': "Football numbers for the match with the player's GPS beside them: who ran a lot but gave little on the ball, and the other way round.",
        'fb_source': 'Event data: {p}. Packing is how many opponents were bypassed by passes and carries.',
        'c_mmin': 'm/min 1→2',
        'c_hsrmin': 'HSR/min',
        'c_admin': 'Acc+dec/min',
        'c_plmin': 'PlayerLoad/min',
        'usual_short': 'usually {v}',
        'm_dist': 'm/min',
        'm_hsr': 'HSR/min',
        'm_ad': 'Acc+dec/min',
        'm_pl': 'PL/min',
        'halves_hint3': 'Second half against first on four measures: metres, HSR, accelerations and decelerations, PlayerLoad (all per minute), each against how this player usually changes (3+ earlier matches). "Worse than usual" only when two or more measures agree, so tactics and chance look less like fatigue.',
        'season': 'Season',
        'season_count': 'Matches in the last 12 months: {n} ({o} official, {f} friendlies).',
        'usual_official': 'The usual match is taken from official matches.',
        'usual_all': 'The usual match is taken from all matches.',
        'this_match': 'this match',
        'official': 'official',
        'friendlies': 'friendlies',
        'ranks': 'This match among {n}: distance #{d}, HSR #{h}, sprint #{s}, accelerations and decelerations #{a}.',
        'last_n': 'Last {n} matches',
        'usual_val': 'usually {v}',
        'c_date': 'Date',
        'c_match': 'Match',
        'c_n90': 'Players 90′',
        'c_top': 'Top speed',
        'avg': 'Usual (without this match)',
        'c_usual90': 'usual per 90',
        'c_usual': 'Usual',
        'c_hdrop': 'HSR change',
        'c_husual': 'HSR usual',
        'c_verdict': 'Verdict',
        'v_worse': 'worse than usual',
        'v_usual': 'as usual',
        'v_better': 'better than usual',
        'v_no_history': 'few matches',
        'v_no_history_drop': 'clear drop (few matches)',
        'team_usual': 'The team usually: {u}.',
        'worse_list': 'Worse than their usual: {names}.',
        'better_list': 'Better than their usual: {names}.',
        'halves_hint2': 'Second half against first, judged against how this player usually changes (his earlier matches, 3+ needed). Red: 8+ points worse than his usual in distance or 20+ in HSR.',
        'title': 'Match report', 'team': 'Team', 'vs_usual': 'vs usual match', 'no_ref': 'no previous matches to compare',
        'k_dist': 'Distance per player', 'k_hsr': 'HSR per player', 'k_spr': 'Sprint per player', 'k_accdec': 'Accelerations and decelerations',
        'k_top': 'Top speed', 'k_full': 'over {n} players who played the whole match',
        'players': 'Players', 'players_hint': "% of the player's own usual match, per 90 minutes. Green: {pg}% and above, amber: {pr}–{pg}%, red: below {pr}%.",
        'c_no': '#', 'c_player': 'Player', 'c_pos': 'Pos', 'c_min': 'Min', 'c_dist': 'Dist, m', 'c_hsr': 'HSR, m', 'c_spr': 'Sprint, m',
        'c_ad': 'Acc+dec', 'c_vmax': 'Vmax, km/h', 'c_pl': 'PlayerLoad',
        'halves': 'First and second half', 'halves_hint': "Metres per minute and HSR per minute. A drop over 10% after the break is worth a look at the player's fitness.",
        'c_h1': '1st half, m/min', 'c_h2': '2nd half, m/min', 'c_drop': 'Change', 'c_hs1': 'HSR 1st, m/min', 'c_hs2': 'HSR 2nd, m/min',
        'team_drop': 'Team after the break: {d} m/min ({p}), HSR {h}.',
        'no_halves': 'This session has no halves marked in OpenField.',
        'football': 'On the ball (IMPECT / Wyscout)',
        'football_wait': 'Event data (shots, xG, passes, duels) usually arrives the day after the match. Download this report again tomorrow and this part will be filled in.',
        'keepers': 'Goalkeepers', 'gk_note': 'For keepers we compare PlayerLoad, not distance.',
        'sub': 'came on', 'short': 'under 30 min: not compared',
        'source': 'GPS: Catapult OpenField', 'top_by': '{name}, {v} km/h',
    },
    'kk': {
        'fb_pass_short': 'Пастар',
        'fb_demo': 'Демо: футбол бөлімі IMPECT open data матчынан ({m}) алынып, сынақ ойыншыларына байланыстырылған. Нақты клубта дәл осы матч болады.',
        'fb_xg': 'xG',
        'fb_shots': 'Соққылар',
        'fb_packing': 'Packing',
        'fb_pass': 'Пас дәлдігі',
        'fb_wins': 'Доп алу',
        'fb_losses': 'Доп жоғалту',
        'fb_ground': 'Жердегі жекпе-жек',
        'fb_aerial': 'Әуедегі жекпе-жек',
        'fb_shotmap': 'Соққылар: {n}, голдар: {g}. Шеңбер өлшемі — xG.',
        'fb_players': 'Доппен және допсыз ойыншылар',
        'fb_players_hint': 'Матчтағы футбол көрсеткіштері және қасында сол ойыншының GPS-і.',
        'fb_source': 'Оқиға деректері: {p}. Packing — пастар мен доп жүргізу арқылы өтілген қарсыластар саны.',
        'c_mmin': 'м/мин 1→2',
        'c_hsrmin': 'HSR/мин',
        'c_admin': 'Жылд.+теж./мин',
        'c_plmin': 'PlayerLoad/мин',
        'usual_short': 'әдетте {v}',
        'm_dist': 'м/мин',
        'm_hsr': 'HSR/мин',
        'm_ad': 'Жылд.+теж./мин',
        'm_pl': 'PL/мин',
        'halves_hint3': 'Екінші тайм бірінші таймен төрт көрсеткіш бойынша: метр, HSR, жылдамдату мен тежеу, PlayerLoad (бәрі минутына). Әрқайсысы осы ойыншының әдеттегі өзгерісімен салыстырылады (3+ алдыңғы матч). «Әдеттегіден нашар» — екі немесе одан көп көрсеткіш нашарласа ғана.',
        'season': 'Маусым',
        'season_count': 'Соңғы 12 айдағы матчтар: {n} (ресми {o}, жолдастық {f}).',
        'usual_official': '«Әдеттегі матч» ресми матчтар бойынша есептеледі.',
        'usual_all': '«Әдеттегі матч» барлық матчтар бойынша есептеледі.',
        'this_match': 'бұл матч',
        'official': 'ресми',
        'friendlies': 'жолдастық',
        'ranks': 'Бұл матч {n} ішінде: қашықтық {d}-орын, HSR {h}-орын, спринт {s}-орын, жылдамдату мен тежеу {a}-орын.',
        'last_n': 'Соңғы {n} матч',
        'usual_val': 'әдетте {v}',
        'c_date': 'Күні',
        'c_match': 'Матч',
        'c_n90': '90′ ойыншылар',
        'c_top': 'Макс. жылдамдық',
        'avg': 'Әдетте (бұл матчсыз)',
        'c_usual90': '90-ға әдетте',
        'c_usual': 'Әдетте',
        'c_hdrop': 'HSR айырма',
        'c_husual': 'HSR әдетте',
        'c_verdict': 'Қорытынды',
        'v_worse': 'әдеттегіден нашар',
        'v_usual': 'әдеттегідей',
        'v_better': 'әдеттегіден жақсы',
        'v_no_history': 'матч аз',
        'v_no_history_drop': 'айқын төмендеу (матч аз)',
        'team_usual': 'Командада әдетте {u}.',
        'worse_list': 'Өз әдетінен нашар: {names}.',
        'better_list': 'Өз әдетінен жақсы: {names}.',
        'halves_hint2': 'Екінші тайм біріншімен салыстырылады, ал қорытынды — дәл осы ойыншының әдеттегі өзгерісімен (алдыңғы матчтары бойынша, 3+ керек). Қызыл: қашықтықта әдетінен 8+ п.п. немесе HSR-да 20+ нашар.',
        'title': 'Матч бойынша есеп', 'team': 'Команда', 'vs_usual': 'әдеттегі матчқа', 'no_ref': 'салыстыруға алдыңғы матчтар жоқ',
        'k_dist': 'Ойыншыға қашықтық', 'k_hsr': 'Ойыншыға HSR', 'k_spr': 'Ойыншыға спринт', 'k_accdec': 'Жылдамдату мен тежеу',
        'k_top': 'Макс. жылдамдық', 'k_full': 'бүкіл матчты ойнаған {n} ойыншы бойынша',
        'players': 'Ойыншылар', 'players_hint': '% — ойыншының өз әдеттегі матчына, 90 минутқа шаққанда. Жасыл: {pg}% және жоғары, сары: {pr}–{pg}%, қызыл: {pr}%-дан төмен.',
        'c_no': '№', 'c_player': 'Ойыншы', 'c_pos': 'Поз.', 'c_min': 'Мин', 'c_dist': 'Қаш., м', 'c_hsr': 'HSR, м', 'c_spr': 'Спринт, м',
        'c_ad': 'Жылд.+теж.', 'c_vmax': 'Vmax, км/сағ', 'c_pl': 'PlayerLoad',
        'halves': 'Бірінші және екінші тайм', 'halves_hint': 'Минутына метр және минутына HSR. Екінші таймда 10%-дан астам төмендеу — ойыншының дайындығына назар аудару себебі.',
        'c_h1': '1-тайм, м/мин', 'c_h2': '2-тайм, м/мин', 'c_drop': 'Айырма', 'c_hs1': 'HSR 1-тайм, м/мин', 'c_hs2': 'HSR 2-тайм, м/мин',
        'team_drop': 'Команда екінші таймда: {d} м/мин ({p}), HSR {h}.',
        'no_halves': 'Бұл сессияда OpenField-те таймдар белгіленбеген.',
        'football': 'Доппен (IMPECT / Wyscout)',
        'football_wait': 'Оқиға деректері (соққылар, xG, пастар, жекпе-жектер) әдетте матчтан кейінгі күні келеді. Есепті ертең қайта жүктеңіз, бұл бөлім толтырылады.',
        'keepers': 'Қақпашылар', 'gk_note': 'Қақпашыларда қашықтық емес, PlayerLoad салыстырылады.',
        'sub': 'ауыстырудан шықты', 'short': '30 мин-тан аз: салыстырусыз',
        'source': 'GPS: Catapult OpenField', 'top_by': '{name}, {v} км/сағ',
    },
}
GOOD, OK_, LOW = '#1D7F47', '#9A6700', '#C93538'
POS_ORDER = {'GK': 9, 'CB': 1, 'FB': 2, 'DM': 3, 'CM': 3, 'AM': 4, 'W': 5, 'CF': 6}


class _W(Words):
    def __init__(self, lang):
        super().__init__(lang)
        self.m = M[self.lang]

    def __call__(self, key, **kw):
        if key in self.m:
            s = self.m[key]
            return s.format(**{**self.thv, **kw}) if '{' in s else s
        return super().__call__(key, **kw)


def pct_color(p, th: dict | None = None):
    th = th or {'pct_green': 95, 'pct_red': 85}
    if p is None:
        return MUTED
    return GOOD if p >= th['pct_green'] else OK_ if p >= th['pct_red'] else LOW


def _vals(pl) -> dict:
    f = lambda v: float(v or 0)                                # noqa: E731
    return {'dist': f(pl.total_distance_m), 'hsr': f(pl.hsr_distance_m), 'spr': f(pl.sprint_distance_m),
            'ad': f(pl.accelerations) + f(pl.decelerations), 'pl': f(pl.player_load)}


def build(team, session: TrainingSession, lang: str, football_match=None) -> dict:
    w = _W(lang)
    from football.services.thresholds import as_dict, for_club
    w.set_thresholds(as_dict(for_club(team.club)))
    loads = list(PlayerLoad.objects.filter(training_session=session).select_related('player'))
    gk = perf.goalkeepers(team)
    # each player's usual match per 90, from earlier matches he played 45'+
    usual_ids, usual_kind = usual_match_ids(team, session)
    earlier = PlayerLoad.objects.filter(training_session_id__in=usual_ids, duration_min__gte=perf.MATCH_REF_MIN)
    usual = defaultdict(lambda: defaultdict(list))
    team_hist = defaultdict(lambda: defaultdict(list))         # session → metric → values of full-match outfielders
    for pl in earlier.select_related('training_session'):
        mins = float(pl.duration_min)
        for k, v in _vals(pl).items():
            usual[pl.player_id][k].append(v / mins * 90)
        if mins >= 85 and pl.player_id not in gk:
            for k, v in _vals(pl).items():
                team_hist[pl.training_session_id][k].append(v)
    ref = {pid: {k: mean(vs) for k, vs in d.items()} for pid, d in usual.items()}
    team_ref = {k: mean(mean(d[k]) for d in team_hist.values()) for k in ('dist', 'hsr', 'spr', 'ad')} if team_hist else None

    rows, keepers = [], []
    for pl in loads:
        p, mins = pl.player, float(pl.duration_min or 0)
        v = _vals(pl)
        r = ref.get(p.pk)
        comparable = mins >= 30 and r
        pct = {k: round(v[k] / mins * 90 / r[k] * 100) if comparable and r.get(k) else None for k in v}
        row = {'n': p.shirt_number, 'name': p.display_name, 'pos': p.primary_position or '', 'min': round(mins), 'v': v, 'pct': pct,
               'vmax': None if pl.quality_flags else (float(pl.max_speed_kmh) if pl.max_speed_kmh else None),
               'note': '' if comparable else w('short') if mins < 30 else w('no_ref'), 'gk': p.pk in gk, 'player_id': p.pk}
        (keepers if row['gk'] else rows).append(row)
    rows.sort(key=lambda r: (r['min'] < 60, POS_ORDER.get(r['pos'], 7), r['n'] or 99))

    full = [r for r in rows if r['min'] >= 85]
    team_kpi = {}
    for k in ('dist', 'hsr', 'spr', 'ad'):
        now = mean(r['v'][k] for r in full) if full else None
        team_kpi[k] = {'value': now, 'pct': round(now / team_ref[k] * 100) if now and team_ref and team_ref.get(k) else None,
                       'usual': team_ref.get(k) if team_ref else None}
    for r in rows + keepers:                                       # his usual match per 90, for Excel and the season page
        r['usual90'] = ref.get(r['player_id'])
    season = _season(team, session, gk, usual_ids)
    season['kind'] = usual_kind
    fb = football(team, session, football_match, {r['player_id']: r for r in rows + keepers})
    fastest = max((r for r in rows + keepers if r['vmax']), key=lambda r: r['vmax'], default=None)

    # halves: this match, then each player's usual second-half change from his earlier matches
    halves = [h for h in _halves_of(session, gk)]
    usual = _usual_half_change(usual_ids[:20], gk)
    for h in halves:
        h.update(judge_half(h['change'], usual.get(h['player_id'])))
    halves.sort(key=lambda h: (VERDICT_ORDER[h['verdict']], h['drop'] if h['drop'] is not None else 0))
    team_halves = None
    if halves:
        m1, m2 = mean(h['m1'] for h in halves), mean(h['m2'] for h in halves)
        s1, s2 = mean(h['s1'] for h in halves), mean(h['s2'] for h in halves)
        team_usual = [mean(xs) for xs in usual.pop('__team__', {}).values()] if usual else []
        team_halves = {'m2': m2, 'pct': round((m2 / m1 - 1) * 100) if m1 else 0, 'hpct': round((s2 / s1 - 1) * 100) if s1 else 0,
                       'usual': round(mean(team_usual)) if len(team_usual) >= HALF_MIN_MATCHES else None,
                       'worse': [h['name'] for h in halves if h['verdict'] == 'worse'],
                       'better': [h['name'] for h in halves if h['verdict'] == 'better']}

    return {'w': w, 'club': session.club.name, 'logo': session.club.logo, 'session': session,
            'date': session.start.date(), 'team_kpi': team_kpi, 'team_ref': bool(team_ref), 'full_n': len(full), 'fastest': fastest,
            'rows': rows, 'keepers': keepers, 'halves': halves, 'season': season, 'football': fb, 'team_halves': team_halves,
            'generated': timezone.localtime().strftime('%d.%m.%Y %H:%M')}


# Second half against first, judged against the player's own habit (some always drop 6%, some never do).
# Four measures, because one alone is noisy (HSR swings 15–30% between matches) and tactics move running
# more than fatigue does: a player is "worse than usual" only when at least two of them say so.
HALF_MIN_MATCHES = 3          # earlier matches with both halves before we trust "his usual"
HALF_METRICS = ('dist', 'hsr', 'ad', 'pl')          # m/min, HSR m/min, accelerations+decelerations /min, PlayerLoad /min
HALF_MARGIN = {'dist': 8, 'hsr': 20, 'ad': 15, 'pl': 8}        # points beyond his usual (or his own spread, if wider)
HALF_FALLBACK = {'dist': -10, 'hsr': -20, 'ad': -15, 'pl': -10}  # without history: plain thresholds
HALF_AGREE = 2                # measures that must agree
VERDICT_ORDER = {'worse': 0, 'no_history_drop': 1, 'usual': 2, 'no_history': 2, 'better': 3}


def _rate(x, field_a, field_b=None) -> float:
    v = float(getattr(x, field_a) or 0) + (float(getattr(x, field_b) or 0) if field_b else 0)
    return v / float(x.duration_min)


def _halves_of(session, gk) -> list[dict]:
    periods = {p.role: p for p in ActivityPeriod.objects.filter(training_session=session, role__in=('first_half', 'second_half'))}
    if len(periods) != 2:
        return []
    by = defaultdict(dict)
    for x in PeriodLoad.objects.filter(period__in=periods.values()).select_related('player', 'period'):
        by[x.player_id][x.period.role] = x
    out = []
    for pid, h in by.items():
        a, b = h.get('first_half'), h.get('second_half')
        if pid in gk or not (a and b and float(a.duration_min or 0) >= 30 and float(b.duration_min or 0) >= 30):
            continue
        rates = {'dist': ('total_distance_m', None), 'hsr': ('hsr_distance_m', None), 'ad': ('accelerations', 'decelerations'),
                 'pl': ('player_load', None)}
        r1 = {k: _rate(a, *f) for k, f in rates.items()}
        r2 = {k: _rate(b, *f) for k, f in rates.items()}
        change = {k: round((r2[k] / r1[k] - 1) * 100) if r1[k] else None for k in HALF_METRICS}
        out.append({'player_id': pid, 'n': a.player.shirt_number, 'name': a.player.display_name,
                    'm1': r1['dist'], 'm2': r2['dist'], 's1': r1['hsr'], 's2': r2['hsr'], 'r1': r1, 'r2': r2,
                    'change': change, 'drop': change['dist'], 'hdrop': change['hsr']})
    return out


def _usual_half_change(session_ids, gk) -> dict:
    """player → metric → [changes] from earlier matches; '__team__' → session → team distance changes."""
    out = defaultdict(lambda: defaultdict(list))
    team_drops = defaultdict(list)
    for s in TrainingSession.objects.filter(pk__in=session_ids):
        for h in _halves_of(s, gk):
            for k, v in h['change'].items():
                if v is not None:
                    out[h['player_id']][k].append(v)
            if h['drop'] is not None:
                team_drops[s.pk].append(h['drop'])
    result = dict(out)
    result['__team__'] = team_drops
    return result


def judge_half(change: dict, usual: dict | None) -> dict:
    """
    Per measure: worse / better than his own usual change (margin = fixed points or his spread, whichever
    is wider). Verdict: 'worse' when 2+ measures are worse; 'better' when 2+ are better and none worse;
    otherwise 'usual'. Fewer than 3 earlier matches: plain thresholds, 'no_history_drop' when 2+ fell.
    """
    from statistics import pstdev
    if not usual or len(usual.get('dist', [])) < HALF_MIN_MATCHES:
        fell = [k for k in HALF_METRICS if change.get(k) is not None and change[k] <= HALF_FALLBACK[k]]
        return {'usual': {}, 'flags': {k: 'worse' for k in fell},
                'verdict': 'no_history_drop' if len(fell) >= HALF_AGREE else 'no_history'}
    flags, typical = {}, {}
    for k in HALF_METRICS:
        hist = usual.get(k) or []
        if change.get(k) is None or len(hist) < HALF_MIN_MATCHES:
            continue
        u = mean(hist)
        typical[k] = round(u)
        margin = max(HALF_MARGIN[k], pstdev(hist))
        if change[k] <= u - margin:
            flags[k] = 'worse'
        elif change[k] >= u + margin:
            flags[k] = 'better'
    worse = sum(1 for v in flags.values() if v == 'worse')
    better = sum(1 for v in flags.values() if v == 'better')
    verdict = 'worse' if worse >= HALF_AGREE else 'better' if better >= HALF_AGREE and not worse else 'usual'
    return {'usual': typical, 'flags': flags, 'verdict': verdict}


# ---------- football part (IMPECT now, Wyscout later) ----------

def football(team, session, match=None, gps: dict | None = None) -> dict | None:
    """
    Event data for this match: the provider's match on the same day where our players appear,
    or an explicitly chosen one (demo). Team against opponent, our players (with their GPS beside),
    our shots. None until the provider has delivered.
    """
    from collections import Counter
    from football.models import Event, Match, PlayerMatchKpis
    from providers.models import ExternalIdentity

    from clubs.models import Player
    ours = set(Player.objects.filter(current_team=team).values_list('pk', flat=True))
    if match is None:
        day = session.start.date()
        match = (Match.objects.filter(kickoff__date=day, player_kpis__player_id__in=ours).distinct().first())
    if match is None:
        return None
    rows = list(PlayerMatchKpis.objects.filter(match=match).select_related('player', 'team'))
    mine = [r for r in rows if r.player_id in ours]
    if not mine:
        return None
    our_side = Counter(r.team_id for r in mine).most_common(1)[0][0]
    home = match.home_team_id == our_side
    def total(team_id):
        t = Counter()
        for r in rows:
            if r.team_id == team_id:
                for k, v in (r.kpis or {}).items():
                    if isinstance(v, (int, float)):
                        t[k] += v
        return t
    def pack(t):
        passes = t['SUCCESSFUL_PASSES'] + t['UNSUCCESSFUL_PASSES']
        gd = t['WON_GROUND_DUELS'] + t['LOST_GROUND_DUELS']
        ad = t['WON_AERIAL_DUELS'] + t['LOST_AERIAL_DUELS']
        return {'xg': t['SHOT_XG'], 'shots': t['SHOT_AT_GOAL_NUMBER'], 'packing': t['BYPASSED_OPPONENTS'],
                'pass_pct': round(t['SUCCESSFUL_PASSES'] / passes * 100) if passes else None,
                'wins': t['BALL_WIN_NUMBER'], 'losses': t['BALL_LOSS_NUMBER'],
                'ground_pct': round(t['WON_GROUND_DUELS'] / gd * 100) if gd else None,
                'aerial_pct': round(t['WON_AERIAL_DUELS'] / ad * 100) if ad else None}
    opp = match.away_team_id if home else match.home_team_id
    per = defaultdict(lambda: {'sec': 0.0, 'k': Counter(), 'player': None})
    for r in mine:
        d = per[r.player_id]
        d['sec'] += r.play_seconds
        d['player'] = r.player
        for k, v in (r.kpis or {}).items():
            if isinstance(v, (int, float)):
                d['k'][k] += v
    players = []
    for pid, d in per.items():
        k, g = d['k'], (gps or {}).get(pid)
        passes = k['SUCCESSFUL_PASSES'] + k['UNSUCCESSFUL_PASSES']
        players.append({'n': d['player'].shirt_number, 'name': d['player'].display_name, 'min': round(d['sec'] / 60),
                        'xg': k['SHOT_XG'], 'shots': k['SHOT_AT_GOAL_NUMBER'], 'packing': k['BYPASSED_OPPONENTS'],
                        'pass_pct': round(k['SUCCESSFUL_PASSES'] / passes * 100) if passes else None,
                        'wins': k['BALL_WIN_NUMBER'], 'losses': k['BALL_LOSS_NUMBER'],
                        'dist': g['v']['dist'] if g else None, 'hsr': g['v']['hsr'] if g else None})
    players.sort(key=lambda r: -r['min'])
    shots = [{'x': e.x, 'y': e.y, 'xg': e.xg or 0.02, 'goal': e.outcome == 'success'}
             for e in Event.objects.filter(match=match, team_id=our_side, event_type='shot') if e.x is not None]
    demo = ExternalIdentity.objects.filter(object_id__in=[r.player_id for r in mine], method=ExternalIdentity.Method.DEMO).exists()
    our_score, their_score = (match.home_score, match.away_score) if home else (match.away_score, match.home_score)
    return {'match': match, 'provider': mine[0].provider, 'demo': demo,
            'us': {'name': (match.home_team if home else match.away_team).name, 'score': our_score, **pack(total(our_side))},
            'them': {'name': (match.away_team if home else match.home_team).name, 'score': their_score, **pack(total(opp))},
            'players': players, 'shots': shots}


SEASON_DAYS, LAST_N = 365, 5
FRIENDLY_WORDS = ('friendly', 'товарищ', 'жолдастық', 'спарринг', 'sparring')


def is_friendly(session) -> bool:
    return any(x in (session.name or '').lower() for x in FRIENDLY_WORDS)


def usual_match_ids(team, session) -> tuple[list[int], str]:
    """
    Which earlier matches define "usual": an official match is compared with official matches
    (friendlies run at another intensity) once there are 3+ of them; otherwise with every match.
    """
    from datetime import timedelta
    earlier = list(TrainingSession.objects.filter(team=team, session_type='match', start__lt=session.start,
                                                  start__gte=session.start - timedelta(SEASON_DAYS)).order_by('-start'))
    if not is_friendly(session):
        official = [m.pk for m in earlier if not is_friendly(m)]
        if len(official) >= HALF_MIN_MATCHES:
            return official, 'official'
    return [m.pk for m in earlier], 'all'


def _season(team, session, gk, usual_ids) -> dict:
    """The season in one view: every match as a bar, this one's rank, the last five, the usual match."""
    from datetime import timedelta
    matches = list(TrainingSession.objects.filter(team=team, session_type='match', start__lte=session.start,
                                                  start__gte=session.start - timedelta(SEASON_DAYS)).order_by('start'))
    per = defaultdict(lambda: defaultdict(list))
    top = defaultdict(float)
    for pl in PlayerLoad.objects.filter(training_session__in=matches):
        if pl.max_speed_kmh and not pl.quality_flags:
            top[pl.training_session_id] = max(top[pl.training_session_id], float(pl.max_speed_kmh))
        if float(pl.duration_min or 0) >= 85 and pl.player_id not in gk:
            for k, v in _vals(pl).items():
                per[pl.training_session_id][k].append(v)
    rows = []
    for m in matches:
        d = per.get(m.pk)
        if not d:
            continue
        rows.append({'id': m.pk, 'date': m.start.date(), 'name': m.name, 'n': len(d['dist']), 'current': m.pk == session.pk,
                     'friendly': is_friendly(m), **{k: mean(d[k]) for k in ('dist', 'hsr', 'spr', 'ad')}, 'top': top.get(m.pk) or None})
    usual_rows = [r for r in rows if r['id'] in set(usual_ids)]
    avg = {k: mean(r[k] for r in usual_rows) for k in ('dist', 'hsr', 'spr', 'ad')} if usual_rows else {}
    tops = [r['top'] for r in usual_rows if r['top']]
    avg['top'] = mean(tops) if tops else None
    current = next((r for r in rows if r['current']), None)
    pool = usual_rows + ([current] if current else [])
    ranks = {k: 1 + sum(1 for r in pool if r[k] > current[k]) for k in ('dist', 'hsr', 'spr', 'ad')} if current else {}
    return {'rows': rows, 'avg': avg, 'last': rows[-LAST_N:], 'ranks': ranks, 'pool': len(pool),
            'official': sum(1 for r in rows if not r['friendly']), 'friendly': sum(1 for r in rows if r['friendly'])}


def _signed(w, p):
    return '—' if p is None else f"{'+' if p > 0 else ''}{p}%"


def pdf(data: dict) -> bytes:
    from reportlab.graphics.charts.barcharts import VerticalBarChart
    from reportlab.graphics.shapes import Drawing, String
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    _fonts()
    w, C = data['w'], colors.HexColor
    base = ParagraphStyle('b', fontName='FDC', fontSize=8.5, leading=10.5, textColor=C(INK))
    small = ParagraphStyle('s', parent=base, fontSize=7.5, leading=9.5, textColor=C(MUTED))
    bold = ParagraphStyle('bb', parent=base, fontName='FDC-B')
    right = ParagraphStyle('r', parent=base, alignment=2)
    h1 = ParagraphStyle('h1', parent=base, fontName='FDC-B', fontSize=18, leading=21)
    h2 = ParagraphStyle('h2', parent=base, fontName='FDC-B', fontSize=11, leading=14)
    big = ParagraphStyle('big', parent=base, fontName='FDC-B', fontSize=17, leading=20)
    page_w, page_h = A4
    margin = 13 * mm
    width = page_w - 2 * margin
    s = data['session']
    story = []

    # header: crest, club, match
    logo = None
    if data['logo']:
        try:
            raw = base64.b64decode(data['logo'].split(',', 1)[1])
            logo = Image(io.BytesIO(raw), width=16 * mm, height=16 * mm, kind='proportional')
        except Exception:
            logo = None
    title = [Paragraph(w('title'), small), Paragraph(s.name or '', h1),
             Paragraph(f"{w.weekday(data['date'])}, {data['date'].strftime('%d.%m.%Y')}.  {w('source')}", small)]
    head = Table([[logo or '', title, Paragraph(data['club'], ParagraphStyle('club', parent=bold, alignment=2))]],
                 colWidths=[19 * mm if logo else 0.1, width - (19 * mm if logo else 0) - 50 * mm, 50 * mm])
    head.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'MIDDLE'), ('LEFTPADDING', (0, 0), (-1, -1), 0),
                              ('RIGHTPADDING', (0, 0), (-1, -1), 0)]))
    story += [head, Spacer(1, 10)]

    # team tiles
    tk = data['team_kpi']
    def tile(label, value, pct, usual=None, unit=' м'):
        sub = f"<font color='{pct_color(pct, w.th)}'>{_signed(w, None if pct is None else pct - 100)}</font> {w('vs_usual')}" if pct else w('no_ref')
        if usual:
            sub += f"<br/>{w('usual_val', v=w.num(usual) + unit)}"
        return [Paragraph(label, small), Paragraph(value, big), Paragraph(sub, small)]
    fastest = data['fastest']
    tiles = [tile(w('k_dist'), f"{w.num(tk['dist']['value'])} м" if tk['dist']['value'] else '—', tk['dist']['pct'], tk['dist']['usual']),
             tile(w('k_hsr'), f"{w.num(tk['hsr']['value'])} м" if tk['hsr']['value'] else '—', tk['hsr']['pct'], tk['hsr']['usual']),
             tile(w('k_spr'), f"{w.num(tk['spr']['value'])} м" if tk['spr']['value'] else '—', tk['spr']['pct'], tk['spr']['usual']),
             tile(w('k_accdec'), w.num(tk['ad']['value']) if tk['ad']['value'] else '—', tk['ad']['pct'], tk['ad']['usual'], ''),
             [Paragraph(w('k_top'), small), Paragraph(w.num(fastest['vmax'], 1) if fastest else '—', big),
              Paragraph(fastest['name'] if fastest else '', small)]]
    kt = Table([tiles], colWidths=[width / 5] * 5)
    kt.setStyle(TableStyle([('BOX', (i, 0), (i, 0), 0.6, C(LINE)) for i in range(5)] +
                           [('VALIGN', (0, 0), (-1, -1), 'TOP'), ('TOPPADDING', (0, 0), (-1, -1), 6), ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
                            ('BACKGROUND', (0, 0), (-1, -1), C('#F6F7F9'))]))
    story += [Paragraph(w('team'), h2), Spacer(1, 4), kt, Spacer(1, 3),
              Paragraph(w('k_full', n=data['full_n']), small), Spacer(1, 10)]

    # players
    def cell(v, pct, digits=0):
        txt = w.num(v, digits)
        if pct is not None:
            txt += f"<br/><font color='{pct_color(pct, w.th)}' size='7'>{pct}%</font>"
        return Paragraph(txt, right)
    header = [w('c_no'), w('c_player'), w('c_pos'), w('c_min'), w('c_dist'), w('c_hsr'), w('c_spr'), w('c_ad'), w('c_vmax'), w('c_pl')]
    body = [[Paragraph(h, ParagraphStyle('th', parent=small, fontName='FDC-B', alignment=0 if i in (1, 2) else 2)) for i, h in enumerate(header)]]
    styles = []
    all_rows = data['rows'] + data['keepers']
    for i, r in enumerate(all_rows, start=1):
        name = r['name'] + (f"<br/><font color='{MUTED}' size='7'>{r['note']}</font>" if r['note'] else '')
        body.append([Paragraph(str(r['n'] or ''), small), Paragraph(name, bold), Paragraph(r['pos'] or ('GK' if r['gk'] else ''), small),
                     Paragraph(f"{r['min']}′", right), cell(r['v']['dist'], None if r['gk'] else r['pct']['dist']),
                     cell(r['v']['hsr'], None if r['gk'] else r['pct']['hsr']), cell(r['v']['spr'], None if r['gk'] else r['pct']['spr']),
                     cell(r['v']['ad'], r['pct']['ad']), Paragraph(w.num(r['vmax'], 1), right), cell(r['v']['pl'], r['pct']['pl'])])
        if i % 2 == 0:
            styles.append(('BACKGROUND', (0, i), (-1, i), C('#F6F7F9')))
        if r['gk'] and (i == 1 or not all_rows[i - 2]['gk']):
            styles.append(('LINEABOVE', (0, i), (-1, i), 0.8, C(INK)))
    cw = [0.05, 0.22, 0.06, 0.07, 0.1, 0.09, 0.1, 0.1, 0.1, 0.11]
    table = Table(body, colWidths=[width * x for x in cw], repeatRows=1)
    table.setStyle(TableStyle([('LINEBELOW', (0, 0), (-1, 0), 0.8, C(INK)), ('LINEBELOW', (0, 1), (-1, -1), 0.3, C(LINE)),
                               ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'), ('TOPPADDING', (0, 0), (-1, -1), 3),
                               ('BOTTOMPADDING', (0, 0), (-1, -1), 3), ('LEFTPADDING', (0, 0), (-1, -1), 3),
                               ('RIGHTPADDING', (0, 0), (-1, -1), 3)] + styles))
    story += [Paragraph(w('players'), h2), Spacer(1, 2), Paragraph(w('players_hint'), small), Spacer(1, 4), table]
    if data['keepers']:
        story += [Spacer(1, 3), Paragraph(w('gk_note'), small)]

    # halves
    story += [PageBreak(), Paragraph(w('halves'), h2), Spacer(1, 2), Paragraph(w('halves_hint3'), small), Spacer(1, 6)]
    if data['halves']:
        hv = data['halves']
        d = Drawing(width, 150)
        ch = VerticalBarChart()
        ch.x, ch.y, ch.width, ch.height = 30, 38, width - 40, 100
        ch.data = [[round(h['m1'], 1) for h in hv], [round(h['m2'], 1) for h in hv]]
        ch.categoryAxis.categoryNames = [str(h['n'] or '') for h in hv]
        ch.categoryAxis.labels.fontName = 'FDC'
        ch.categoryAxis.labels.fontSize = 7
        ch.valueAxis.labels.fontName = 'FDC'
        ch.valueAxis.labels.fontSize = 7
        ch.valueAxis.valueMin = 0
        ch.bars[0].fillColor = C('#9AA3AF')
        ch.bars[1].fillColor = C(ACCENT)
        ch.bars.strokeColor = None
        ch.barSpacing, ch.groupSpacing = 1, 6
        d.add(ch)
        d.add(String(30, 8, f"■ {w('c_h1')}", fontName='FDC', fontSize=7, fillColor=C('#6B7482')))
        d.add(String(130, 8, f"■ {w('c_h2')}", fontName='FDC', fontSize=7, fillColor=C(ACCENT)))
        th = data['team_halves']
        line = w('team_drop', d=w.num(th['m2'], 1), p=_signed(w, th['pct']), h=_signed(w, th['hpct']))
        if th['usual'] is not None:
            line += ' ' + w('team_usual', u=_signed(w, th['usual']))
        if th['worse']:
            line += f" <font color='{LOW}'>{w('worse_list', names=', '.join(th['worse']))}</font>"
        if th['better']:
            line += f" <font color='{GOOD}'>{w('better_list', names=', '.join(th['better']))}</font>"
        story += [d, Spacer(1, 4), Paragraph(line, base), Spacer(1, 6)]
        VCOL = {'worse': LOW, 'no_history_drop': OK_, 'usual': INK, 'no_history': MUTED, 'better': GOOD}
        FCOL = {'worse': LOW, 'better': GOOD}
        cols = [w('c_no'), w('c_player'), w('c_mmin'), w('c_hsrmin'), w('c_admin'), w('c_plmin'), w('c_verdict')]
        hb = [[Paragraph(x, ParagraphStyle('th2', parent=small, fontName='FDC-B', alignment=0 if j in (1, 6) else 2)) for j, x in enumerate(cols)]]
        def chg(h, k):
            c = h['change'].get(k)
            color = FCOL.get(h['flags'].get(k), INK if h['verdict'] not in ('no_history',) else MUTED)
            txt = f"<font color='{color}'>{_signed(w, c)}</font>"
            if k in h['usual']:
                txt += f"<br/><font color='{MUTED}' size='6.5'>{w('usual_short', v=_signed(w, h['usual'][k]))}</font>"
            return Paragraph(txt, right)
        for h in hv:
            hb.append([Paragraph(str(h['n'] or ''), small), Paragraph(h['name'], bold),
                       Paragraph(f"{w.num(h['m1'], 0)} → {w.num(h['m2'], 0)}<br/>{chg(h, 'dist').text}", right),
                       chg(h, 'hsr'), chg(h, 'ad'), chg(h, 'pl'),
                       Paragraph(f"<font color='{VCOL[h['verdict']]}'>{w('v_' + h['verdict'])}</font>", base)])
        ht = Table(hb, colWidths=[width * x for x in (0.05, 0.25, 0.15, 0.12, 0.13, 0.12, 0.18)], repeatRows=1)
        ht.setStyle(TableStyle([('LINEBELOW', (0, 0), (-1, 0), 0.8, C(INK)), ('LINEBELOW', (0, 1), (-1, -1), 0.3, C(LINE)),
                                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'), ('TOPPADDING', (0, 0), (-1, -1), 3), ('BOTTOMPADDING', (0, 0), (-1, -1), 3)]))
        story += [ht]
    else:
        story += [Paragraph(w('no_halves'), base)]

    sz = data['season']
    if len(sz['rows']) > 1:
        block = [Paragraph(w('season'), h2), Spacer(1, 2),
                 Paragraph(w('season_count', n=len(sz['rows']), o=sz['official'], f=sz['friendly']) + ' ' +
                           w('usual_official' if sz['kind'] == 'official' else 'usual_all'), small), Spacer(1, 4)]
        rows = sz['rows']
        def season_chart(key, label):
            dch = Drawing(width / 2 - 6, 110)
            bc = VerticalBarChart()
            bc.x, bc.y, bc.width, bc.height = 28, 14, width / 2 - 40, 78
            bc.data = [[round(r[key]) for r in rows]]
            bc.categoryAxis.categoryNames = ['' for _ in rows]
            bc.categoryAxis.visibleTicks = 0
            bc.valueAxis.labels.fontName = 'FDC'
            bc.valueAxis.labels.fontSize = 6.5
            bc.valueAxis.valueMin = 0
            bc.bars.strokeColor = None
            bc.barSpacing = 0
            bc.groupSpacing = max(0.5, 4 - len(rows) / 12)
            for i, r in enumerate(rows):
                bc.bars[(0, i)].fillColor = C(ACCENT) if r['current'] else C('#D9DDE3') if r['friendly'] else C('#9AA3AF')
            dch.add(bc)
            dch.add(String(28, 100, label, fontName='FDC-B', fontSize=7.5, fillColor=C(INK)))
            return dch
        charts = Table([[season_chart('dist', w('k_dist')), season_chart('hsr', w('k_hsr'))]], colWidths=[width / 2] * 2)
        charts.setStyle(TableStyle([('LEFTPADDING', (0, 0), (-1, -1), 0), ('RIGHTPADDING', (0, 0), (-1, -1), 0)]))
        legend = (f"<font color='{ACCENT}'>■</font> {w('this_match')}   <font color='#9AA3AF'>■</font> {w('official')}   "
                  f"<font color='#C3C9D2'>■</font> {w('friendlies')}")
        block += [charts, Paragraph(legend, small), Spacer(1, 4)]
        if sz['ranks']:
            rk = sz['ranks']
            block += [Paragraph(w('ranks', n=sz['pool'], d=rk['dist'], h=rk['hsr'], s=rk['spr'], a=rk['ad']), base), Spacer(1, 6)]
        sh = [[Paragraph(x, ParagraphStyle('th3', parent=small, fontName='FDC-B', alignment=0 if j < 2 else 2))
               for j, x in enumerate([w('c_date'), w('last_n', n=len(sz['last'])), w('c_n90'), w('c_dist'), w('c_hsr'), w('c_spr'), w('c_ad'), w('c_top')])]]
        st = []
        for i, m in enumerate(sz['last'], start=1):
            fn = bold if m['current'] else base
            rs = ParagraphStyle('rr', parent=fn, alignment=2)
            sh.append([Paragraph(m['date'].strftime('%d.%m'), fn), Paragraph(m['name'], fn), Paragraph(str(m['n']), rs),
                       Paragraph(w.num(m['dist']), rs), Paragraph(w.num(m['hsr']), rs), Paragraph(w.num(m['spr']), rs),
                       Paragraph(w.num(m['ad']), rs), Paragraph(w.num(m['top'], 1), rs)])
            if m['current']:
                st.append(('BACKGROUND', (0, i), (-1, i), C('#FDEBDD')))
        a = sz['avg']
        if a.get('dist'):
            ab = ParagraphStyle('ab', parent=bold, alignment=2)
            sh.append([Paragraph(w('avg'), bold), '', '', Paragraph(w.num(a['dist']), ab), Paragraph(w.num(a['hsr']), ab),
                       Paragraph(w.num(a['spr']), ab), Paragraph(w.num(a['ad']), ab), Paragraph(w.num(a['top'], 1), ab)])
            st += [('LINEABOVE', (0, -1), (-1, -1), 0.8, C(INK)), ('SPAN', (0, -1), (2, -1))]
        stt = Table(sh, colWidths=[width * x for x in (0.08, 0.32, 0.09, 0.1, 0.1, 0.1, 0.1, 0.11)], repeatRows=1)
        stt.setStyle(TableStyle([('LINEBELOW', (0, 0), (-1, 0), 0.8, C(INK)), ('LINEBELOW', (0, 1), (-1, -2), 0.3, C(LINE)),
                                 ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                                 ('TOPPADDING', (0, 0), (-1, -1), 3), ('BOTTOMPADDING', (0, 0), (-1, -1), 3)] + st))
        story += [Spacer(1, 14), KeepTogether(block + [stt])]

    fb = data['football']
    if not fb:
        story += [Spacer(1, 14), KeepTogether([Paragraph(w('football'), h2), Spacer(1, 4),
                  Table([[Paragraph(w('football_wait'), base)]], colWidths=[width],
                        style=TableStyle([('BOX', (0, 0), (-1, -1), 0.6, C(LINE)), ('BACKGROUND', (0, 0), (-1, -1), C('#F6F7F9')),
                                          ('TOPPADDING', (0, 0), (-1, -1), 8), ('BOTTOMPADDING', (0, 0), (-1, -1), 8)]))])]
    else:
        m, us, them = fb['match'], fb['us'], fb['them']
        story += [PageBreak(), Paragraph(w('football'), h2), Spacer(1, 2)]
        if fb['demo']:
            story += [Paragraph(w('fb_demo', m=f"{m.home_team.name} – {m.away_team.name}, {m.kickoff.date().strftime('%d.%m.%Y')}"),
                                ParagraphStyle('demo', parent=small, textColor=C(ACCENT))), Spacer(1, 4)]
        story += [Paragraph(f"{us['name']} <font color='{ACCENT}'>{us['score']}:{them['score']}</font> {them['name']}", h1), Spacer(1, 2),
                  Paragraph(w('fb_source', p=fb['provider'].upper()), small), Spacer(1, 8)]
        def f1(v, d=2):
            return '—' if v is None else w.num(v, d)
        def pc(v):
            return '—' if v is None else f'{v}%'
        lines = [(w('fb_xg'), f1(us['xg']), f1(them['xg'])), (w('fb_shots'), f1(us['shots'], 0), f1(them['shots'], 0)),
                 (w('fb_packing'), f1(us['packing'], 0), f1(them['packing'], 0)), (w('fb_pass'), pc(us['pass_pct']), pc(them['pass_pct'])),
                 (w('fb_wins'), f1(us['wins'], 0), f1(them['wins'], 0)), (w('fb_losses'), f1(us['losses'], 0), f1(them['losses'], 0)),
                 (w('fb_ground'), pc(us['ground_pct']), pc(them['ground_pct'])), (w('fb_aerial'), pc(us['aerial_pct']), pc(them['aerial_pct']))]
        cmp_ = Table([[Paragraph('', small), Paragraph(us['name'], ParagraphStyle('u', parent=bold, alignment=2)),
                       Paragraph(them['name'], ParagraphStyle('t', parent=small, alignment=2))]] +
                     [[Paragraph(l, base), Paragraph(a_, ParagraphStyle('u2', parent=bold, alignment=2)),
                       Paragraph(b_, ParagraphStyle('t2', parent=base, alignment=2, textColor=C(MUTED)))] for l, a_, b_ in lines],
                     colWidths=[width * 0.22, width * 0.12, width * 0.14])
        cmp_.setStyle(TableStyle([('LINEBELOW', (0, 0), (-1, 0), 0.8, C(INK)), ('LINEBELOW', (0, 1), (-1, -1), 0.3, C(LINE)),
                                  ('TOPPADDING', (0, 0), (-1, -1), 3), ('BOTTOMPADDING', (0, 0), (-1, -1), 3)]))
        # shot map: attacking half turned so the goal is at the top; size = xG, filled = goal
        from reportlab.graphics.shapes import Circle, Line, Rect
        pw = width * 0.48
        k_ = pw / 68
        ph = 52.5 * k_
        sm = Drawing(pw, ph + 14)
        X = lambda y: y * k_                                            # noqa: E731  across the pitch
        Y = lambda x: 14 + (x - 52.5) * k_                              # noqa: E731  towards goal
        white = C('#FFFFFF')
        sm.add(Rect(0, 14, pw, ph, fillColor=C('#1F3A2B'), strokeColor=None))
        for shape in (Rect(X(13.84), Y(88.5), 40.32 * k_, 16.5 * k_, fillColor=None, strokeColor=white, strokeWidth=0.6),
                      Rect(X(24.84), Y(99.5), 18.32 * k_, 5.5 * k_, fillColor=None, strokeColor=white, strokeWidth=0.6),
                      Rect(X(30.34), Y(105), 7.32 * k_, 1.2 * k_, fillColor=white, strokeColor=None),
                      Circle(X(34), Y(94), 0.7, fillColor=white, strokeColor=None),
                      Line(0, Y(104.9), pw, Y(104.9), strokeColor=white, strokeWidth=0.6)):
            sm.add(shape)
        for sh in sorted(fb['shots'], key=lambda q: q['goal']):
            if sh['x'] < 52.5:
                continue
            r = 2 + 8 * min(1, sh['xg']) ** 0.5
            sm.add(Circle(X(sh['y']), Y(sh['x']), r, fillColor=C(ACCENT) if sh['goal'] else None,
                          strokeColor=C(ACCENT) if sh['goal'] else white, strokeWidth=0.8))
        sm.add(String(0, 2, w('fb_shotmap', n=len(fb['shots']), g=sum(1 for q in fb['shots'] if q['goal'])), fontName='FDC', fontSize=7,
                      fillColor=C(MUTED)))
        top = Table([[cmp_, sm]], colWidths=[width * 0.5, width * 0.5])
        top.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'TOP'), ('LEFTPADDING', (0, 0), (-1, -1), 0)]))
        story += [top, Spacer(1, 10), Paragraph(w('fb_players'), h2), Spacer(1, 2), Paragraph(w('fb_players_hint'), small), Spacer(1, 4)]
        hd = [w('c_no'), w('c_player'), w('c_min'), w('fb_xg'), w('fb_shots'), w('fb_packing'), w('fb_pass_short'), w('fb_wins'), w('fb_losses'),
              w('c_dist'), w('c_hsr')]
        pb = [[Paragraph(x, ParagraphStyle('th4', parent=small, fontName='FDC-B', alignment=0 if j == 1 else 2)) for j, x in enumerate(hd)]]
        for r in fb['players']:
            pb.append([Paragraph(str(r['n'] or ''), small), Paragraph(r['name'], bold), Paragraph(f"{r['min']}′", right),
                       Paragraph(f1(r['xg']), right), Paragraph(f1(r['shots'], 0), right), Paragraph(f1(r['packing'], 0), right),
                       Paragraph(pc(r['pass_pct']), right), Paragraph(f1(r['wins'], 0), right), Paragraph(f1(r['losses'], 0), right),
                       Paragraph(f1(r['dist'], 0), ParagraphStyle('g', parent=right, textColor=C(MUTED))),
                       Paragraph(f1(r['hsr'], 0), ParagraphStyle('g2', parent=right, textColor=C(MUTED)))])
        pt = Table(pb, colWidths=[width * x for x in (0.05, 0.19, 0.06, 0.07, 0.08, 0.09, 0.1, 0.09, 0.07, 0.1, 0.1)], repeatRows=1)
        pt.setStyle(TableStyle([('LINEBELOW', (0, 0), (-1, 0), 0.8, C(INK)), ('LINEBELOW', (0, 1), (-1, -1), 0.3, C(LINE)),
                                ('LINEBEFORE', (9, 0), (9, -1), 0.6, C(LINE)), ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                                ('TOPPADDING', (0, 0), (-1, -1), 3), ('BOTTOMPADDING', (0, 0), (-1, -1), 3)]))
        story += [pt]

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont('FDC', 7)
        canvas.setFillColor(C(MUTED))
        canvas.drawString(margin, 8 * mm, f"Football Data Center.  {w('generated', t=data['generated'])}")
        canvas.drawRightString(page_w - margin, 8 * mm, w('page', n=doc.page))
        canvas.setFillColor(C(ACCENT))
        canvas.rect(margin, page_h - 8 * mm, 18 * mm, 1.2 * mm, stroke=0, fill=1)
        canvas.restoreState()

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=margin, rightMargin=margin, topMargin=13 * mm, bottomMargin=14 * mm,
                            title=f"{w('title')}: {s.name}", author='Football Data Center')
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()


def xlsx(data: dict) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter

    w = data['w']
    wb = Workbook()
    ws = wb.active
    ws.title = w('players')[:30]
    ws['A1'] = f"{w('title')}: {data['session'].name}, {data['date'].strftime('%d.%m.%Y')}"
    ws['A1'].font = Font(bold=True, size=14)
    header = [w('c_no'), w('c_player'), w('c_pos'), w('c_min'), w('c_dist'), '%', w('c_hsr'), '%', w('c_spr'), '%', w('c_ad'), '%',
              w('c_vmax'), w('c_pl'), '%', f"{w('c_dist')} {w('c_usual90')}", f"{w('c_hsr')} {w('c_usual90')}",
              f"{w('c_spr')} {w('c_usual90')}", f"{w('c_ad')} {w('c_usual90')}"]
    for c, h in enumerate(header, start=1):
        ws.cell(row=3, column=c, value=h).font = Font(bold=True)
    for i, r in enumerate(data['rows'] + data['keepers'], start=4):
        p = r['pct']
        vals = [r['n'], r['name'], 'GK' if r['gk'] else r['pos'], r['min'], round(r['v']['dist']), p['dist'], round(r['v']['hsr']), p['hsr'],
                round(r['v']['spr']), p['spr'], round(r['v']['ad']), p['ad'], r['vmax'], round(r['v']['pl']), p['pl']]
        u = r.get('usual90') or {}
        vals += [round(u[k]) if u.get(k) is not None else None for k in ('dist', 'hsr', 'spr', 'ad')]
        for c, v in enumerate(vals, start=1):
            ws.cell(row=i, column=c, value=v)
    if data['halves']:
        hs = wb.create_sheet(w('halves')[:30])
        head = [w('c_no'), w('c_player')] + [x for k in HALF_METRICS for x in (f"{w('m_' + k)} 1", f"{w('m_' + k)} 2", f"{w('m_' + k)} %",
                                                                            f"{w('m_' + k)} {w('c_usual')}")] + [w('c_verdict')]
        for c, h in enumerate(head, start=1):
            hs.cell(row=1, column=c, value=h).font = Font(bold=True)
        for i, h in enumerate(data['halves'], start=2):
            vals = [h['n'], h['name']]
            for k in HALF_METRICS:
                vals += [round(h['r1'][k], 2), round(h['r2'][k], 2), h['change'][k], h['usual'].get(k)]
            for c, v in enumerate(vals + [w('v_' + h['verdict'])], start=1):
                hs.cell(row=i, column=c, value=v)
    if data['season']['rows']:
        ss = wb.create_sheet(w('season')[:30])
        for c, h in enumerate([w('c_date'), w('c_match'), w('c_n90'), w('c_dist'), w('c_hsr'), w('c_spr'), w('c_ad'), w('c_top')], start=1):
            ss.cell(row=1, column=c, value=h).font = Font(bold=True)
        for i, m in enumerate(data['season']['rows'], start=2):
            for c, v in enumerate([m['date'], m['name'], m['n'], round(m['dist']), round(m['hsr']), round(m['spr']), round(m['ad']),
                                   m['top']], start=1):
                cell = ss.cell(row=i, column=c, value=v)
                if m['current']:
                    cell.font = Font(bold=True)
            ss.cell(row=i, column=1).number_format = 'DD.MM.YYYY'
    for sheet in wb.worksheets:
        for c in range(1, 20):
            sheet.column_dimensions[get_column_letter(c)].width = 22 if c == 2 else 11
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
