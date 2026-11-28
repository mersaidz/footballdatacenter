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
        'players': 'Игроки', 'players_hint': '% — к его собственному обычному матчу в пересчёте на 90 минут. Зелёный: 95% и выше, жёлтый: 85–95%, красный: ниже 85%.',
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
        'players': 'Players', 'players_hint': "% of the player's own usual match, per 90 minutes. Green: 95% and above, amber: 85–95%, red: below 85%.",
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
        'players': 'Ойыншылар', 'players_hint': '% — ойыншының өз әдеттегі матчына, 90 минутқа шаққанда. Жасыл: 95% және жоғары, сары: 85–95%, қызыл: 85%-дан төмен.',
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
            return s.format(**kw) if kw else s
        return super().__call__(key, **kw)


def pct_color(p):
    if p is None:
        return MUTED
    return GOOD if p >= 95 else OK_ if p >= 85 else LOW


def _vals(pl) -> dict:
    f = lambda v: float(v or 0)                                # noqa: E731
    return {'dist': f(pl.total_distance_m), 'hsr': f(pl.hsr_distance_m), 'spr': f(pl.sprint_distance_m),
            'ad': f(pl.accelerations) + f(pl.decelerations), 'pl': f(pl.player_load)}


def build(team, session: TrainingSession, lang: str) -> dict:
    w = _W(lang)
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
    fastest = max((r for r in rows + keepers if r['vmax']), key=lambda r: r['vmax'], default=None)

    # halves: this match, then each player's usual second-half change from his earlier matches
    halves = [h for h in _halves_of(session, gk)]
    usual = _usual_half_change(usual_ids[:20], gk)
    for h in halves:
        u = usual.get(h['player_id'])
        h.update(judge_half(h['drop'], h['hdrop'], u))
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
            'rows': rows, 'keepers': keepers, 'halves': halves, 'season': season, 'team_halves': team_halves,
            'generated': timezone.localtime().strftime('%d.%m.%Y %H:%M')}


# Second half against first, judged against the player's own habit (some always drop 6%, some never do).
HALF_MIN_MATCHES = 3          # earlier matches with both halves before we trust "his usual"
HALF_DIST_MARGIN, HALF_HSR_MARGIN = 8, 20   # points beyond his usual (or beyond his own spread, if wider)
FALLBACK_DIST_DROP, FALLBACK_HSR_DROP = -10, -20   # without history: the plain thresholds
VERDICT_ORDER = {'worse': 0, 'no_history_drop': 1, 'usual': 2, 'no_history': 2, 'better': 3}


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
        m1, m2 = float(a.total_distance_m or 0) / float(a.duration_min), float(b.total_distance_m or 0) / float(b.duration_min)
        s1, s2 = float(a.hsr_distance_m or 0) / float(a.duration_min), float(b.hsr_distance_m or 0) / float(b.duration_min)
        out.append({'player_id': pid, 'n': a.player.shirt_number, 'name': a.player.display_name, 'm1': m1, 'm2': m2, 's1': s1, 's2': s2,
                    'drop': round((m2 / m1 - 1) * 100) if m1 else None, 'hdrop': round((s2 / s1 - 1) * 100) if s1 else None})
    return out


def _usual_half_change(session_ids, gk) -> dict:
    """player → {'drop': [...], 'hdrop': [...]} from earlier matches; '__team__' → session → team drops."""
    earlier = TrainingSession.objects.filter(pk__in=session_ids)
    out = defaultdict(lambda: defaultdict(list))
    team_drops = defaultdict(list)
    for s in earlier:
        for h in _halves_of(s, gk):
            if h['drop'] is not None:
                out[h['player_id']]['drop'].append(h['drop'])
                team_drops[s.pk].append(h['drop'])
            if h['hdrop'] is not None:
                out[h['player_id']]['hdrop'].append(h['hdrop'])
    result = dict(out)
    result['__team__'] = team_drops
    return result


def judge_half(drop, hdrop, usual) -> dict:
    """
    'worse' / 'usual' / 'better' than the player's own second-half habit; without 3+ earlier matches
    fall back to plain thresholds ('no_history_drop' when he dropped more than 10% / HSR 20%).
    """
    from statistics import pstdev
    if not usual or len(usual.get('drop', [])) < HALF_MIN_MATCHES or drop is None:
        dropped = (drop is not None and drop <= FALLBACK_DIST_DROP) or (hdrop is not None and hdrop <= FALLBACK_HSR_DROP)
        return {'usual_drop': None, 'usual_hdrop': None, 'verdict': 'no_history_drop' if dropped else 'no_history'}
    ud, uh = mean(usual['drop']), mean(usual['hdrop']) if usual.get('hdrop') else None
    md = max(HALF_DIST_MARGIN, pstdev(usual['drop']))
    mh = max(HALF_HSR_MARGIN, pstdev(usual['hdrop'])) if uh is not None and len(usual['hdrop']) > 1 else HALF_HSR_MARGIN
    worse = drop <= ud - md or (uh is not None and hdrop is not None and hdrop <= uh - mh)
    better = not worse and drop >= ud + md
    return {'usual_drop': round(ud), 'usual_hdrop': round(uh) if uh is not None else None,
            'verdict': 'worse' if worse else 'better' if better else 'usual'}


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
        sub = f"<font color='{pct_color(pct)}'>{_signed(w, None if pct is None else pct - 100)}</font> {w('vs_usual')}" if pct else w('no_ref')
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
            txt += f"<br/><font color='{pct_color(pct)}' size='7'>{pct}%</font>"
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
    story += [PageBreak(), Paragraph(w('halves'), h2), Spacer(1, 2), Paragraph(w('halves_hint2'), small), Spacer(1, 6)]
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
        hb = [[Paragraph(x, ParagraphStyle('th2', parent=small, fontName='FDC-B', alignment=0 if j in (1, 8) else 2))
               for j, x in enumerate([w('c_no'), w('c_player'), w('c_h1'), w('c_h2'), w('c_drop'), w('c_usual'), w('c_hdrop'),
                                      w('c_husual'), w('c_verdict')])]]
        for h in hv:
            vc = VCOL[h['verdict']]
            hb.append([Paragraph(str(h['n'] or ''), small), Paragraph(h['name'], bold), Paragraph(w.num(h['m1'], 1), right),
                       Paragraph(w.num(h['m2'], 1), right), Paragraph(f"<font color='{vc}'>{_signed(w, h['drop'])}</font>", right),
                       Paragraph(_signed(w, h['usual_drop']), ParagraphStyle('u', parent=right, textColor=C(MUTED))),
                       Paragraph(f"<font color='{vc}'>{_signed(w, h['hdrop'])}</font>", right),
                       Paragraph(_signed(w, h['usual_hdrop']), ParagraphStyle('u2', parent=right, textColor=C(MUTED))),
                       Paragraph(f"<font color='{vc}'>{w('v_' + h['verdict'])}</font>", base)])
        ht = Table(hb, colWidths=[width * x for x in (0.05, 0.22, 0.09, 0.09, 0.09, 0.09, 0.09, 0.09, 0.19)], repeatRows=1)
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

    story += [Spacer(1, 14), KeepTogether([Paragraph(w('football'), h2), Spacer(1, 4),
              Table([[Paragraph(w('football_wait'), base)]], colWidths=[width],
                    style=TableStyle([('BOX', (0, 0), (-1, -1), 0.6, C(LINE)), ('BACKGROUND', (0, 0), (-1, -1), C('#F6F7F9')),
                                      ('TOPPADDING', (0, 0), (-1, -1), 8), ('BOTTOMPADDING', (0, 0), (-1, -1), 8)]))])]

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
        for c, h in enumerate([w('c_no'), w('c_player'), w('c_h1'), w('c_h2'), w('c_drop'), w('c_usual'), w('c_hs1'), w('c_hs2'),
                               w('c_hdrop'), w('c_husual'), w('c_verdict')], start=1):
            hs.cell(row=1, column=c, value=h).font = Font(bold=True)
        for i, h in enumerate(data['halves'], start=2):
            for c, v in enumerate([h['n'], h['name'], round(h['m1'], 1), round(h['m2'], 1), h['drop'], h['usual_drop'], round(h['s1'], 1),
                                   round(h['s2'], 1), h['hdrop'], h['usual_hdrop'], w('v_' + h['verdict'])], start=1):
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
