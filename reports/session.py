"""
Training session report: what the session gave each player, against the match and against
the usual session on this match day (MD-3 against earlier MD-3s), then drill by drill.

  Page 1: team tiles (session vs match, vs the usual session on this MD), players.
  Page 2: drills: duration, players, team averages, intensity per minute.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
from statistics import mean

from django.utils import timezone

from football.models import ActivityPeriod, PeriodLoad, PlayerLoad, TrainingSession
from football.services import day_load
from football.services import performance as perf

from . import kit
from .columns import MAX_PDF, columns, default_metrics, keepers_only, one
from .daily import INK, MUTED

TEXTS = {
    'ru': {
        'title': 'Отчёт по тренировке', 'team': 'Команда', 'players': 'Игроки', 'drills': 'Упражнения',
        'k_dist': 'Дистанция', 'k_hsr': 'HSR', 'k_spr': 'Спринт', 'k_ad': 'Ускорения + торможения', 'k_pl': 'PlayerLoad',
        'of_match': '{p}% матча', 'usual_md': 'обычно на {md}: {v}', 'usual_day': 'обычно: {v}', 'no_usual': 'не с чем сравнить',
        'tiles_hint': 'Среднее по игрокам, которые провели всю тренировку ({n}). % матча — к средней матчевой нагрузке команды за 90 минут.',
        'c_no': '№', 'c_player': 'Игрок', 'c_min': 'Мин', 'c_dist': 'Дист., м', 'c_hsr': 'HSR, м', 'c_spr': 'Спринт, м',
        'c_ad': 'Уск.+торм.', 'c_pl': 'PL', 'c_vmax': 'Vmax, км/ч', 'c_rpe': 'RPE', 'c_srpe': 'sRPE', 'c_match_pct': '% матча',
        'c_drill': 'Упражнение', 'c_players_n': 'Игроков', 'c_mmin': 'м/мин', 'c_hsr_min': 'HSR м/мин', 'c_ad_min': 'Уск.+торм./мин',
        'c_pl_min': 'PL/мин', 'c_role': 'Тип',
        'players_hint': 'Показатели — из выбранного набора метрик. Под дистанцией и HSR — % от собственной матчевой нагрузки игрока за 90 минут (его матчи от 45′), под Vmax — % от его лучшей скорости.',
        'drills_hint': 'Средние по игрокам в упражнении. Интенсивность в минуту сравнима между упражнениями разной длины.',
        'partial': 'часть тренировки', 'alternate': 'индивидуально',
        'gk_note': 'Вратари отдельно: их нагрузку описывают PlayerLoad и нырки, а не беговые метрики.',
        'no_drills': 'В OpenField тренировка не разбита на упражнения.',
        'day_match2': 'К матчу {md}, типичный игрок: {items}', 'of_target': 'цель {v}%', 'in_corridor': 'в коридоре {n} из {of} игроков',
        'off_players': 'Вне коридора: {who}', 'individual_list': 'Индивидуально, без оценки: {who}',
        'day_md2': 'К обычной {md}: {items} — {verdict}', 'mv_mixed': 'по-разному',
        'mm_dist': 'дистанция', 'mm_hsr': 'HSR', 'mm_spr': 'спринт', 'mm_ad': 'уск.+торм.',
        'tv_in': 'в коридоре', 'tv_above': 'выше цели', 'tv_below': 'ниже цели',
        'day_md': 'К обычной {md}: {c} ({verdict})', 'mv_usual': 'как обычно', 'mv_higher': 'тяжелее', 'mv_lower': 'легче',
        'collect_match': 'Сравнение с матчем: накапливаем данные, матчей {n} из {need}',
        'collect_md': 'Сравнение с обычной {md}: накапливаем данные, {n} из {need}',
        'keepers': 'Вратари', 'keepers_hint': 'Вратарский набор метрик: в отчёте только вратари.', 'md_none': 'без привязки к матчу', 'sheet_drills': 'Упражнения', 'min_unit': 'мин',
        'more_in_excel': 'Ещё {n} показателей набора — в Excel.',
    },
    'en': {
        'title': 'Training session report', 'team': 'Team', 'players': 'Players', 'drills': 'Drills',
        'k_dist': 'Distance', 'k_hsr': 'HSR', 'k_spr': 'Sprint', 'k_ad': 'Accelerations + decelerations', 'k_pl': 'PlayerLoad',
        'of_match': '{p}% of a match', 'usual_md': 'usual on {md}: {v}', 'usual_day': 'usual: {v}', 'no_usual': 'nothing to compare with',
        'tiles_hint': 'Average of players who did the whole session ({n}). % of a match: against the team’s match load per 90 minutes.',
        'c_no': 'No', 'c_player': 'Player', 'c_min': 'Min', 'c_dist': 'Dist, m', 'c_hsr': 'HSR, m', 'c_spr': 'Sprint, m',
        'c_ad': 'Acc+Dec', 'c_pl': 'PL', 'c_vmax': 'Vmax, km/h', 'c_rpe': 'RPE', 'c_srpe': 'sRPE', 'c_match_pct': '% match',
        'c_drill': 'Drill', 'c_players_n': 'Players', 'c_mmin': 'm/min', 'c_hsr_min': 'HSR m/min', 'c_ad_min': 'Acc+Dec/min',
        'c_pl_min': 'PL/min', 'c_role': 'Type',
        'players_hint': 'Measures from the chosen metric set. Under distance and HSR: % of the player’s own match load per 90 minutes (his matches of 45′+); under Vmax: % of his best speed.',
        'drills_hint': 'Averages of the players in the drill. Per-minute intensity compares drills of different length.',
        'partial': 'part of the session', 'alternate': 'individual',
        'gk_note': 'Keepers apart: PlayerLoad and dives describe their load, not running.',
        'no_drills': 'The session is not split into drills in OpenField.',
        'day_match2': 'Against the match {md}, typical player: {items}', 'of_target': 'target {v}%', 'in_corridor': '{n} of {of} players in the corridor',
        'off_players': 'Outside the corridor: {who}', 'individual_list': 'Individual, not judged: {who}',
        'day_md2': 'Against the usual {md}: {items} — {verdict}', 'mv_mixed': 'mixed',
        'mm_dist': 'distance', 'mm_hsr': 'HSR', 'mm_spr': 'sprint', 'mm_ad': 'acc+dec',
        'tv_in': 'in the corridor', 'tv_above': 'above target', 'tv_below': 'below target',
        'day_md': 'Against the usual {md}: {c} ({verdict})', 'mv_usual': 'as usual', 'mv_higher': 'harder', 'mv_lower': 'easier',
        'collect_match': 'Against the match: collecting data, {n} of {need} matches',
        'collect_md': 'Against the usual {md}: collecting data, {n} of {need}',
        'keepers': 'Goalkeepers', 'keepers_hint': 'A keepers’ metric set: only keepers are in the report.', 'md_none': 'not tied to a match', 'sheet_drills': 'Drills', 'min_unit': 'min',
        'more_in_excel': '{n} more measures of the set are in Excel.',
    },
}
ROLE_TEXT = {'ru': {'warm_up': 'разминка', 'drill': 'упражнение', 'top_up': 'добор', 'recovery': 'восстановление', 'rehab': 'реабилитация',
                    'segment': 'часть', 'unknown': ''},
             'en': {'warm_up': 'warm-up', 'drill': 'drill', 'top_up': 'top-up', 'recovery': 'recovery', 'rehab': 'rehab',
                    'segment': 'segment', 'unknown': ''}}


def _v(pl) -> dict:
    f = lambda x: float(x or 0)                                 # noqa: E731
    return {'dist': f(pl.total_distance_m), 'hsr': f(pl.hsr_distance_m), 'spr': f(pl.sprint_distance_m),
            'ad': f(pl.accelerations) + f(pl.decelerations), 'pl': f(pl.player_load)}


def _team_mean(loads, gk) -> dict | None:
    full = [pl for pl in loads if pl.player_id not in gk and (pl.participation or 'full') == 'full']
    if not full:
        return None
    return {k: mean(_v(pl)[k] for pl in full) for k in ('dist', 'hsr', 'spr', 'ad', 'pl')} | {'n': len(full)}


def build(team, session: TrainingSession, lang: str, metrics=None) -> dict:
    from wellness.services import rpe_for_session

    w = kit.TextsWords(lang, TEXTS, team.club)
    defs = metrics or default_metrics(team.club)
    cols = columns(defs)
    day = session.start.date()
    gk = perf.goalkeepers(team)
    loads = list(PlayerLoad.objects.filter(training_session=session).select_related('player'))
    history = perf.team_rows(team, end=day)
    team_ref = perf.match_reference(history, None, gk)          # team match demand per 90
    ref_map = {'dist': 'dist', 'hsr': 'hsr', 'spr': 'spr', 'pl': 'pl'}

    # judged twice: against the match and against the earlier sessions with the same MD code (each needs 4 of them)
    judged = day_load.compare(session)
    vs_md = judged['vs_md'] if judged else {}
    usual = vs_md.get('usual') if vs_md.get('ready') else None
    match_ready = bool(judged and judged['vs_match']['ready'])
    now = _team_mean(loads, gk)
    team_kpi = {}
    for k in ('dist', 'hsr', 'spr', 'ad', 'pl'):
        v = now[k] if now else None
        ref90 = (team_ref.get('acc', 0) + team_ref.get('dec', 0)) if k == 'ad' else team_ref.get(ref_map[k])
        team_kpi[k] = {'value': v, 'of_match': round(v / ref90 * 100) if v and ref90 and match_ready else None,
                       'usual': usual.get(k) if usual else None}

    # players
    rpe = rpe_for_session(session)
    best = defaultdict(float)
    for r in history:
        if r.vmax:
            best[r.player_id] = max(best[r.player_id], r.vmax)
    rows, keepers = [], []
    for pl in loads:
        p, v = pl.player, _v(pl)
        own = perf.match_reference(history, p.pk, gk)
        own_ad = (own.get('acc', 0) + own.get('dec', 0)) or None
        vmax = float(pl.max_speed_for_reports) if pl.max_speed_for_reports else None
        row = {'n': p.shirt_number, 'name': p.display_name, 'player_id': p.pk, 'min': round(float(pl.duration_min or 0)), 'v': v,
               'pct': {'dist': round(v['dist'] / own['dist'] * 100) if own.get('dist') else None,
                       'hsr': round(v['hsr'] / own['hsr'] * 100) if own.get('hsr') else None,
                       'ad': round(v['ad'] / own_ad * 100) if own_ad else None},
               'vmax': vmax, 'vmax_pct': round(vmax / best[p.pk] * 100) if vmax and best.get(p.pk) else None,
               'rpe': (rpe.get(p.pk) or {}).get('rpe'), 'srpe': (rpe.get(p.pk) or {}).get('srpe'),
               'note': w(pl.participation) if pl.participation in ('partial', 'alternate') else '', 'gk': p.pk in gk,
               'cols': one(pl, cols)}
        (keepers if row['gk'] else rows).append(row)
    rows.sort(key=lambda r: (bool(r['note']), -r['v']['dist']))
    gk_only = keepers_only(defs) and bool(keepers)
    if gk_only:
        rows = []
    keepers.sort(key=lambda r: r['n'] or 99)

    # drills
    drills = []
    for period in ActivityPeriod.objects.filter(training_session=session).order_by('start'):
        pls = [x for x in PeriodLoad.objects.filter(period=period) if x.player_id not in gk]
        mins = (period.end - period.start).total_seconds() / 60
        if not pls or mins < 1:
            continue
        vs = [_v(x) for x in pls]
        avg = {k: mean(x[k] for x in vs) for k in ('dist', 'hsr', 'ad', 'pl')}
        drills.append({'name': period.name, 'role': ROLE_TEXT.get(w.lang, ROLE_TEXT['ru']).get(period.role, ''),
                       'min': round(mins), 'players': len(pls), **avg,
                       'per_min': {k: avg[k] / mins for k in ('dist', 'hsr', 'ad', 'pl')}})

    end = session.end or (session.start + timedelta(minutes=max((r['min'] for r in rows + keepers), default=0)))
    return {'w': w, 'club': session.club.name, 'logo': session.club.logo, 'session': session, 'date': day,
            'md': session.md_code, 'duration': round((end - session.start).total_seconds() / 60),
            'team_kpi': team_kpi, 'full_n': now['n'] if now else 0, 'judged': judged,
            'rows': rows, 'keepers': keepers, 'drills': [] if gk_only else drills, 'cols': cols, 'gk_only': gk_only,
            'generated': timezone.localtime().strftime('%d.%m.%Y %H:%M')}


def judged_line(w, data) -> str:
    """Two lines in words: the day against the match (four measures and the corridor) and against the same day before."""
    j = data['judged']
    if not j:
        return ''
    m, d = j['vs_match'], j['vs_md']
    names = {k: w('mm_' + k) for k in ('dist', 'hsr', 'spr', 'ad')}
    if m['ready']:
        parts = []
        for k, x in m['measures'].items():
            if x['pct'] is None:
                continue
            txt = f"{names[k]} {x['pct']}%" + (f" ({w('of_target', v=x['target'])})" if x['target'] else '')
            parts.append(f'<b>{txt}</b>' if x['verdict'] in ('above', 'below') else txt)
        line = w('day_match2', md=m.get('md') or d['md'] or '', items=', '.join(parts))
        if m['players']:
            line += ' — ' + w('in_corridor', n=m['in'], of=m['players'])
        if m['off_players']:
            arrow = {'above': '↑', 'below': '↓'}
            who = [f"{p['name']} ({', '.join(names[k] + arrow[v] for k, _pct, v in p['off'])})" for p in m['off_players'][:6]]
            line += '<br/>' + w('off_players', who='; '.join(who) + (' …' if len(m['off_players']) > 6 else ''))
    else:
        line = w('collect_match', n=m['matches'], need=m['need'])
    line += '<br/>'
    if d['md']:
        if d['ready']:
            items = ', '.join(f"{names[k]} {'+' if x['change'] > 0 else ''}{x['change']}%" for k, x in d['measures'].items() if x['change'] is not None)
            line += w('day_md2', md=d['md'], items=items, verdict=w('mv_' + d['verdict']))
        else:
            line += w('collect_md', md=d['md'], n=d['sessions'], need=d['need'])
    if j.get('individual'):
        line += '<br/>' + w('individual_list', who=', '.join(r['name'] for r in j['individual']))
    return line


def pdf(data: dict) -> bytes:
    from reportlab.lib import colors
    from reportlab.platypus import Paragraph, Spacer

    st, w, C = kit.styles(), data['w'], colors.HexColor
    wide = len(data['cols'][:MAX_PDF]) > 7
    width = kit.page_width(landscape_page=wide)
    s, d = data['session'], data['date']
    sub = f"{w.weekday(d)}, {d.strftime('%d.%m.%Y')} · {data['md'] or w('md_none')} · {data['duration']} {w('min_unit')}"
    story = [kit.header(st, width, data['logo'], w('title'), s.name or '', sub, data['club']), Spacer(1, 10)]

    tk = data['team_kpi']
    def tile(key, unit):
        k = tk[key]
        val = f"{w.num(k['value'])}{unit}" if k['value'] else '—'
        lines = []
        if k['of_match'] is not None:
            lines.append(f"<font color='{INK}'><b>{w('of_match', p=k['of_match'])}</b></font>")
        if k['usual']:
            lines.append(w('usual_md', md=data['md'], v=w.num(k['usual']) + unit) if data['md'] else w('usual_day', v=w.num(k['usual']) + unit))
        return (w(f'k_{key}'), val, '<br/>'.join(lines) or w('no_usual'))
    if not data['gk_only']:                    # the team's running says nothing about a keepers' session
        story += [Paragraph(w('team'), st['h2']), Spacer(1, 4),
                  kit.tiles(st, width, [tile('dist', ' м'), tile('hsr', ' м'), tile('spr', ' м'), tile('ad', ''), tile('pl', '')]),
                  Spacer(1, 4), Paragraph(judged_line(w, data), st['base']),
                  Spacer(1, 3), Paragraph(w('tiles_hint', n=data['full_n']), st['small']), Spacer(1, 10)]

    # players: the columns of the chosen metric set; % of his match under distance and HSR, % of his best under Vmax
    cols = data['cols'][:MAX_PDF]
    under = {'total_distance': lambda r: None if r['gk'] else r['pct']['dist'],
             'hsr_distance': lambda r: None if r['gk'] else r['pct']['hsr'], 'max_speed': lambda r: r['vmax_pct']}
    head = [w('c_no'), w('c_player')] + [c['title'] for c in cols] + [w('c_rpe'), w('c_srpe')]
    body = [[Paragraph(h, st['th'] if i < 2 else st['th_r']) for i, h in enumerate(head)]]
    for r in data['rows'] + data['keepers']:
        name = r['name'] + (f"<br/><font color='{MUTED}' size='7'>{r['note']}</font>" if r['note'] else '')
        cells = []
        for c, v in zip(cols, r['cols']):
            txt = w.num(v, c['decimals'])
            pct = under[c['key']](r) if c['key'] in under else None
            if pct is not None:
                txt += f"<br/><font color='{MUTED}' size='7'>{pct}%</font>"
            cells.append(Paragraph(txt, st['right']))
        body.append([Paragraph(str(r['n'] or ''), st['small']), Paragraph(name, st['bold'])] + cells +
                    [Paragraph(str(r['rpe'] or '—'), st['right']), Paragraph(w.num(r['srpe']), st['right'])])
    gk_row = [len(data['rows']) + 1] if data['keepers'] and data['rows'] else []
    rest = 1 - 0.05 - 0.2
    frac = [0.05, 0.2] + [rest * 0.86 / len(cols)] * len(cols) + [rest * 0.06, rest * 0.08]
    story += [Paragraph(w('keepers') if data['gk_only'] else w('players'), st['h2']), Spacer(1, 2),
              Paragraph(w('keepers_hint') if data['gk_only'] else w('players_hint'), st['small']), Spacer(1, 4),
              kit.table(body, width, frac, rule_rows=gk_row)]
    if len(data['cols']) > MAX_PDF:
        story += [Spacer(1, 3), Paragraph(w('more_in_excel', n=len(data['cols']) - MAX_PDF), st['small'])]
    if data['keepers'] and not data['gk_only']:
        story += [Spacer(1, 3), Paragraph(w('gk_note'), st['small'])]

    if not data['gk_only']:
        story += [Spacer(1, 12), Paragraph(w('drills'), st['h2']), Spacer(1, 2)]
    if data['gk_only']:
        pass
    elif data['drills']:
        head = [w('c_drill'), w('c_role'), w('c_min'), w('c_players_n'), w('c_dist'), w('c_mmin'), w('c_hsr_min'), w('c_ad_min'), w('c_pl_min')]
        body = [[Paragraph(h, st['th'] if i < 2 else st['th_r']) for i, h in enumerate(head)]]
        top = max(x['per_min']['dist'] for x in data['drills'])
        for x in data['drills']:
            hot = x['per_min']['dist'] >= 0.9 * top
            body.append([Paragraph(x['name'], st['bold']), Paragraph(x['role'], st['small']), Paragraph(f"{x['min']}′", st['right']),
                         Paragraph(str(x['players']), st['right']), Paragraph(w.num(x['dist']), st['right']),
                         Paragraph(f"<b>{w.num(x['per_min']['dist'])}</b>" if hot else w.num(x['per_min']['dist']), st['right']),
                         Paragraph(w.num(x['per_min']['hsr'], 1), st['right']), Paragraph(w.num(x['per_min']['ad'], 2), st['right']),
                         Paragraph(w.num(x['per_min']['pl'], 1), st['right'])])
        story += [Paragraph(w('drills_hint'), st['small']), Spacer(1, 4),
                  kit.table(body, width, [0.27, 0.11, 0.07, 0.08, 0.1, 0.09, 0.1, 0.1, 0.08])]
    else:
        story.append(Paragraph(w('no_drills'), st['small']))
    return kit.build_pdf(story, w, f"{w('title')} {d.isoformat()}", data['generated'], landscape_page=wide)


def xlsx(data: dict) -> bytes:
    from openpyxl import Workbook

    w = data['w']
    wb = Workbook()
    head = [w('c_no'), w('c_player')] + [c['title'] for c in data['cols']] + [f"{w('c_dist')} {w('c_match_pct')}",
                                                                          f"{w('c_hsr')} {w('c_match_pct')}", '% Vmax', w('c_rpe'), w('c_srpe')]
    rows = [[r['n'], r['name'] + (f" ({r['note']})" if r['note'] else '')] + r['cols'] +
            [r['pct']['dist'], r['pct']['hsr'], r['vmax_pct'], r['rpe'], r['srpe']] for r in data['rows'] + data['keepers']]
    caption = f"{w('title')}: {data['session'].name}, {data['date'].strftime('%d.%m.%Y')} ({data['md'] or w('md_none')})"
    kit.sheet(wb, w('players'), head, rows, first=True, caption=caption)
    if data['drills']:
        kit.sheet(wb, w('sheet_drills'), [w('c_drill'), w('c_role'), w('c_min'), w('c_players_n'), w('c_dist'), w('c_mmin'),
                                          w('c_hsr_min'), w('c_ad_min'), w('c_pl_min')],
                  [[x['name'], x['role'], x['min'], x['players'], round(x['dist']), round(x['per_min']['dist'], 1),
                    round(x['per_min']['hsr'], 1), round(x['per_min']['ad'], 2), round(x['per_min']['pl'], 2)] for x in data['drills']],
                  wide_col=1)
    return kit.xlsx_bytes(wb)
