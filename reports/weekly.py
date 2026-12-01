"""
Weekly team report (Monday to Sunday): how the week was built day by day, what each player
got against the week before and his own usual week, and where he stands going into the next one.

  Page 1 (landscape): week tiles, team load per day (bars, with MD codes), players.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from statistics import mean

from django.utils import timezone

from clubs.models import Player
from football.models import PlayerLoad
from football.services import performance as perf

from . import kit
from .columns import columns, combine, default_metrics, keepers_only
from .daily import ACCENT, MUTED, STATUS_COLOR, acwr_color

TEXTS = {
    'ru': {
        'title': 'Недельный отчёт', 'week': 'Неделя {a} — {b}', 'days': 'Нагрузка по дням', 'players': 'Игроки',
        'k_sessions': 'Тренировок', 'k_matches': 'Матчей', 'k_dist': 'Дистанция на игрока', 'k_hsr': 'HSR на игрока',
        'k_ad': 'Уск.+торм. на игрока', 'vs_prev': '{p} к прошлой неделе', 'no_prev': 'прошлой недели нет',
        'k_matches_sub': 'тренировок: {n}', 'rest': 'выходной',
        'days_hint': 'Средняя дистанция игрока, который провёл тренировку целиком (без вратарей). Подпись — код дня относительно матча.',
        'c_no': '№', 'c_player': 'Игрок', 'c_sess': 'Сессий', 'c_min': 'Мин', 'c_dist': 'Дист., км', 'c_prev': 'Дист. к прошл.',
        'c_usual': 'Дист. к обычной', 'c_hsr': 'HSR, м', 'c_spr': 'Спринт, м', 'c_ad': 'Уск.+торм.', 'c_pl': 'PL', 'c_srpe': 'sRPE',
        'c_mono': 'Моното-<br/>нность', 'c_acwr': 'ACWR', 'c_status': 'На след. неделю',
        'players_hint': 'Показатели — из выбранного набора метрик, суммы за неделю (скорость — максимум). К прошл. — дистанция к прошлой неделе; к обычной — к его средней неделе за 4 предыдущие. '
                        'Монотонность выше 2 — все дни похожи по тяжести (риск перегрузки). Статус — на понедельник следующей недели.',
        'gk_note': 'Вратари отдельно: их ACWR считается по PlayerLoad.',
        'no_data': 'На этой неделе тренировок нет.',
        'mono_xlsx': 'Монотонность', 'more_in_excel': 'Ещё {n} показателей набора — в Excel.', 'sheet_days': 'По дням', 'c_day': 'День', 'c_md': 'Код', 'c_session': 'Сессия', 'c_players_n': 'Игроков',
    },
    'en': {
        'title': 'Weekly report', 'week': 'Week {a} — {b}', 'days': 'Load per day', 'players': 'Players',
        'k_sessions': 'Sessions', 'k_matches': 'Matches', 'k_dist': 'Distance per player', 'k_hsr': 'HSR per player',
        'k_ad': 'Acc+Dec per player', 'vs_prev': '{p} vs last week', 'no_prev': 'no previous week',
        'k_matches_sub': 'sessions: {n}', 'rest': 'rest',
        'days_hint': 'Average distance of a player who did the whole session (keepers apart). Label: the day’s code relative to the match.',
        'c_no': 'No', 'c_player': 'Player', 'c_sess': 'Sessions', 'c_min': 'Min', 'c_dist': 'Dist, km', 'c_prev': 'vs prev',
        'c_usual': 'vs usual', 'c_hsr': 'HSR, m', 'c_spr': 'Sprint, m', 'c_ad': 'Acc+Dec', 'c_pl': 'PL', 'c_srpe': 'sRPE',
        'c_mono': 'Mono-<br/>tony', 'c_acwr': 'ACWR', 'c_status': 'Next week',
        'players_hint': 'Measures from the chosen metric set, week totals (speed: the top). vs prev: distance against last week; vs usual: against his average week of the 4 before. '
                        'Monotony above 2: every day equally hard (overload risk). Status: on Monday of the next week.',
        'gk_note': 'Keepers apart: their ACWR uses PlayerLoad.',
        'no_data': 'No sessions this week.',
        'mono_xlsx': 'Monotony', 'more_in_excel': '{n} more measures of the set are in Excel.', 'sheet_days': 'Days', 'c_day': 'Day', 'c_md': 'Code', 'c_session': 'Session', 'c_players_n': 'Players',
    },
}


MAX_WEEK = 8        # measures next to the fixed columns in the PDF


def week_of(day: date) -> tuple[date, date]:
    start = day - timedelta(day.weekday())
    return start, start + timedelta(6)


def _signed(p) -> str:
    return '—' if p is None else f"{'+' if p > 0 else ''}{p}%"


def build(team, day: date | None, lang: str, metrics=None) -> dict:
    from wellness.services import internal_load

    w = kit.TextsWords(lang, TEXTS, team.club)
    defs = metrics or default_metrics(team.club)
    cols = columns(defs)
    day = day or perf.last_session_day(team) or timezone.localdate()
    start, end = week_of(day)
    gk = perf.goalkeepers(team)
    rows = perf.team_rows(team, start=start - timedelta(28), end=end)
    week = [r for r in rows if start <= r.day <= end]

    # days
    days = []
    for d in perf._days(start, end):
        rs = [r for r in week if r.day == d]
        if not rs:
            days.append({'date': d, 'md': '', 'name': '', 'is_match': False, 'dist': None, 'hsr': None, 'ad': None, 'players': 0})
            continue
        full = [r for r in rs if r.player_id not in gk and r.participation in ('full', '')] or [r for r in rs if r.player_id not in gk]
        if any(r.is_match for r in rs):
            full = [r for r in full if r.is_match and r.minutes >= 60] or full
        names = sorted({r.name for r in rs if r.name})
        days.append({'date': d, 'md': next((r.md for r in rs if r.md), ''), 'name': ' + '.join(names), 'is_match': any(r.is_match for r in rs),
                     'dist': mean(r.vals['dist'] for r in full) if full else None, 'hsr': mean(r.vals['hsr'] for r in full) if full else None,
                     'ad': mean(r.vals['acc'] + r.vals['dec'] for r in full) if full else None, 'players': len({r.player_id for r in rs})})

    # players: this week, last week, and the 4 weeks before
    by = defaultdict(lambda: defaultdict(lambda: defaultdict(float)))      # player → week index (0 = this) → metric
    sessions = defaultdict(set)
    for r in rows:
        k = (start - r.day).days // 7 + 1 if r.day < start else 0
        b = by[r.player_id][k]
        for m in ('dist', 'hsr', 'spr', 'pl'):
            b[m] += r.vals[m]
        b['ad'] += r.vals['acc'] + r.vals['dec']
        b['min'] += r.minutes
        if k == 0:
            sessions[r.player_id].add(r.session_id)
    week_loads = defaultdict(list)
    for pl in PlayerLoad.objects.filter(club=team.club, training_session__team=team,
                                        training_session__start__date__gte=start, training_session__start__date__lte=end):
        week_loads[pl.player_id].append(pl)
    status = {p['player_id']: p for p in perf.squad_status(team, end + timedelta(1)).get('players', [])}
    players = {p.pk: p for p in Player.objects.filter(club=team.club, pk__in=[pid for pid in by if by[pid].get(0)])}
    out, keepers = [], []
    for pid, p in players.items():
        now, prev = by[pid][0], by[pid].get(1)
        before = [by[pid][k]['dist'] for k in (1, 2, 3, 4) if by[pid].get(k)]
        usual = mean(before) if len(before) >= 2 else None
        il = internal_load(p, end)
        s = status.get(pid) or {}
        row = {'n': p.shirt_number, 'name': p.display_name, 'player_id': pid, 'sessions': len(sessions[pid]), 'min': round(now['min']),
               'dist': now['dist'], 'hsr': now['hsr'], 'spr': now['spr'], 'ad': now['ad'], 'pl': now['pl'],
               'vs_prev': round((now['dist'] / prev['dist'] - 1) * 100) if prev and prev['dist'] else None,
               'vs_usual': round((now['dist'] / usual - 1) * 100) if usual else None,
               'srpe': il['week_load'] or None, 'monotony': il['monotony'], 'mono_high': il['monotony_high'],
               'level': s.get('level'), 'acwr': s.get('acwr_distance'), 'gk': pid in gk, 'cols': combine(week_loads[pid], cols)}
        (keepers if row['gk'] else out).append(row)
    out.sort(key=lambda r: -r['dist'])
    if keepers_only(defs) and keepers:
        out = []                                                       # a keepers' set: the keepers only
    keepers.sort(key=lambda r: r['n'] or 99)

    def per_player(k, metric):
        vals = [by[pid][k][metric] for pid in by if pid not in gk and by[pid].get(k) and by[pid][k]['min'] >= 30]
        return mean(vals) if vals else None
    tiles = {m: {'value': per_player(0, m), 'prev': per_player(1, m)} for m in ('dist', 'hsr', 'ad')}
    return {'w': w, 'club': team.club.name, 'logo': team.club.logo, 'team': team.name, 'start': start, 'end': end,
            'days': days, 'rows': out, 'keepers': keepers, 'tiles': tiles, 'cols': cols,
            'n_sessions': len({r.session_id for r in week if not r.is_match}), 'n_matches': len({r.session_id for r in week if r.is_match}),
            'generated': timezone.localtime().strftime('%d.%m.%Y %H:%M')}


def _bars(data, width):
    """Team distance per day, one bar per day, MD code under it; matches in the accent colour."""
    from reportlab.graphics.shapes import Drawing, Line, Rect, String
    from reportlab.lib import colors
    from reportlab.lib.units import mm

    w, C = data['w'], colors.HexColor
    h = 46 * mm
    dr = Drawing(width, h)
    top = max([d['dist'] or 0 for d in data['days']] + [1])
    slot = width / 7
    base_y, plot_h = 14 * mm, h - 22 * mm
    dr.add(Line(0, base_y, width, base_y, strokeColor=C('#D5D9E0'), strokeWidth=0.5))
    for i, d in enumerate(data['days']):
        x = i * slot + slot * 0.22
        bw = slot * 0.56
        label = f"{w.weekday(d['date'])} {d['date'].strftime('%d.%m')}"
        dr.add(String(i * slot + slot / 2, base_y - 4.2 * mm, label, fontName='FDC', fontSize=7, fillColor=C(MUTED), textAnchor='middle'))
        dr.add(String(i * slot + slot / 2, base_y - 8.2 * mm, d['md'] or (w('rest') if not d['dist'] else ''), fontName='FDC-B', fontSize=7,
                      fillColor=C(ACCENT if d['is_match'] else '#1F2937'), textAnchor='middle'))
        if d['dist']:
            bh = d['dist'] / top * plot_h
            dr.add(Rect(x, base_y, bw, bh, fillColor=C(ACCENT if d['is_match'] else '#5B6B85'), strokeColor=None))
            dr.add(String(x + bw / 2, base_y + bh + 1.5 * mm, w.num(d['dist']), fontName='FDC-B', fontSize=7.5,
                          fillColor=C('#1F2937'), textAnchor='middle'))
            if d['hsr']:
                dr.add(String(x + bw / 2, base_y + bh + 5 * mm, f"HSR {w.num(d['hsr'])}", fontName='FDC', fontSize=6.5,
                              fillColor=C(MUTED), textAnchor='middle'))
    return dr


def pdf(data: dict) -> bytes:
    from reportlab.platypus import Paragraph, Spacer

    st, w = kit.styles(), data['w']
    width = kit.page_width(landscape_page=True)
    a, b = data['start'], data['end']
    title = w('week', a=a.strftime('%d.%m'), b=b.strftime('%d.%m.%Y'))
    story = [kit.header(st, width, data['logo'], w('title'), title, data['team'], data['club']), Spacer(1, 8)]
    if not any(d['dist'] for d in data['days']):
        story.append(Paragraph(w('no_data'), st['base']))
        return kit.build_pdf(story, w, w('title'), data['generated'], landscape_page=True)

    t = data['tiles']
    def tile(key, unit, digits=0, scale=1):
        v, prev = t[key]['value'], t[key]['prev']
        sub = w('vs_prev', p=_signed(round((v / prev - 1) * 100))) if v and prev else w('no_prev')
        return (w(f'k_{key}'), f"{w.num(v / scale, digits)}{unit}" if v else '—', sub)
    story += [kit.tiles(st, width, [(w('k_matches'), str(data['n_matches']), w('k_matches_sub', n=data['n_sessions'])),
                                    tile('dist', ' км', 1, 1000), tile('hsr', ' м'), tile('ad', '')]), Spacer(1, 10),
              Paragraph(w('days'), st['h2']), Spacer(1, 2), Paragraph(w('days_hint'), st['small']), Spacer(1, 2),
              _bars(data, width), Spacer(1, 8)]

    cols = data['cols'][:MAX_WEEK]
    head = ([w('c_no'), w('c_player'), w('c_sess')] + [c['title'] for c in cols] +
            [w('c_prev'), w('c_usual'), w('c_srpe'), w('c_mono'), w('c_acwr'), w('c_status')])
    body = [[Paragraph(h, st['th'] if i < 2 else st['th_r']) for i, h in enumerate(head)]]
    for r in data['rows'] + data['keepers']:
        mono = w.num(r['monotony'], 1) if r['monotony'] else '—'
        if r['mono_high']:
            mono = f"<font color='#9A6700'><b>{mono}</b></font>"
        lvl = r['level']
        body.append([Paragraph(str(r['n'] or ''), st['small']), Paragraph(r['name'] + (' (GK)' if r['gk'] else ''), st['bold']),
                     Paragraph(str(r['sessions']), st['right'])] +
                    [Paragraph(w.num(v, c['decimals']), st['right']) for c, v in zip(cols, r['cols'])] +
                    [Paragraph(_signed(r['vs_prev']), st['right']), Paragraph(_signed(r['vs_usual']), st['right']),
                     Paragraph(w.num(r['srpe']), st['right']), Paragraph(mono, st['right']),
                     Paragraph(f"<font color='{acwr_color(r['acwr'], w.th)}'>{w.num(r['acwr'], 2)}</font>", st['right']),
                     Paragraph(f"<font color='{STATUS_COLOR[lvl]}'><b>{w('lvl_' + lvl)}</b></font>" if lvl else '—', st['right'])])
    gk_row = [len(data['rows']) + 1] if data['keepers'] and data['rows'] else []
    story += [Paragraph(w('players'), st['h2']), Spacer(1, 2), Paragraph(w('players_hint'), st['small']), Spacer(1, 4),
              kit.table(body, width, [0.035, 0.13, 0.045] + [0.41 / len(cols)] * len(cols) + [0.055, 0.06, 0.055, 0.055, 0.045, 0.11],
                        rule_rows=gk_row)]
    if len(data['cols']) > MAX_WEEK:
        story += [Spacer(1, 3), Paragraph(w('more_in_excel', n=len(data['cols']) - MAX_WEEK), st['small'])]
    if data['keepers']:
        story += [Spacer(1, 3), Paragraph(w('gk_note'), st['small'])]
    return kit.build_pdf(story, w, f"{w('title')} {a.isoformat()}", data['generated'], landscape_page=True)


def xlsx(data: dict) -> bytes:
    from openpyxl import Workbook

    w = data['w']
    wb = Workbook()
    head = ([w('c_no'), w('c_player'), w('c_sess')] + [c['title'] for c in data['cols']] +
            [w('c_prev'), w('c_usual'), w('c_srpe'), w('mono_xlsx'), w('c_acwr'), w('c_status')])
    rows = [[r['n'], r['name'], r['sessions']] + r['cols'] + [r['vs_prev'], r['vs_usual'], r['srpe'], r['monotony'], r['acwr'],
                                                             w('lvl_' + r['level']) if r['level'] else None] for r in data['rows'] + data['keepers']]
    caption = f"{w('title')}: {data['team']}, {data['start'].strftime('%d.%m')}–{data['end'].strftime('%d.%m.%Y')}"
    kit.sheet(wb, w('players'), head, rows, first=True, caption=caption)
    kit.sheet(wb, w('sheet_days'), [w('c_day'), w('c_md'), w('c_session'), w('c_players_n'), w('c_dist'), w('c_hsr'), w('c_ad')],
              [[d['date'].strftime('%d.%m.%Y'), d['md'], d['name'], d['players'], round(d['dist']) if d['dist'] else None,
                round(d['hsr']) if d['hsr'] else None, round(d['ad']) if d['ad'] else None] for d in data['days']], wide_col=3)
    return kit.xlsx_bytes(wb)
