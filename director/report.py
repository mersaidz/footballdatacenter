"""Director's overview on paper (A4 portrait): squad today, minutes, injuries, staff work. No diagnoses."""
from __future__ import annotations

from datetime import date

from django.utils import timezone

from reports import kit

REGIONS = {
    'ru': {'head': 'голова', 'neck': 'шея', 'shoulder': 'плечевой сустав', 'upper_arm': 'плечо', 'elbow': 'локоть', 'forearm': 'предплечье',
           'wrist': 'запястье', 'hand': 'кисть', 'chest': 'грудь', 'thoracic_spine': 'грудной отдел', 'lumbosacral': 'поясница',
           'abdomen': 'живот', 'hip_groin': 'таз / пах', 'thigh': 'бедро', 'knee': 'колено', 'lower_leg': 'голень', 'ankle': 'голеностоп',
           'foot': 'стопа', 'region_unspecified': '—'},
    'en': {'thoracic_spine': 'thoracic spine', 'upper_arm': 'upper arm', 'lower_leg': 'lower leg', 'hip_groin': 'hip / groin',
           'region_unspecified': '—'},
}
TEXTS = {
    'ru': {
        'title': 'Обзор для спортивного директора', 'period': 'Период {a} — {b}',
        't_avail': 'Доступны сегодня', 't_avail_sub': 'из {n} в составе', 't_out': 'Не тренируются', 't_out_sub': 'облегчённо: {n}',
        't_next': 'Ближайший матч', 't_next_sub': 'готовы {r}, под вопросом {d}', 't_none': 'не запланирован',
        't_u21': 'Минуты U21', 't_u21_sub': 'от всех игровых минут', 't_burden': 'Бремя травм', 't_burden_sub': 'дн на 1000 ч; год назад {p}',
        't_checkin': 'Ответы на опросник', 't_checkin_sub': 'за 4 недели',
        'out_now': 'Кто сейчас не в строю', 'c_player': 'Игрок', 'c_why': 'Причина', 'c_status': 'Статус', 'c_since': 'С', 'c_back': 'Вернётся',
        'nobody_out': 'Все игроки в строю.', 's_out': 'не тренируется', 's_mod': 'облегчённо',
        'reasons': {'injury': 'травма', 'illness': 'болезнь', 'load_management': 'управление нагрузкой', 'personal': 'личное',
                    'suspension': 'дисквалификация', 'international': 'сборная'},
        'minutes': 'Игровые минуты', 'minutes_hint': 'Доля — от всех минут команды ({g} игр × 90). Скоростной бег за неделю — среднее за последние 4 недели; '
                   'для тех, кто играет меньше {low}%, в скобках — сколько это от недели основных игроков ({ref} м).',
        'c_age': 'Возр.', 'c_apps': 'Игр', 'c_min': 'Минут', 'c_share': 'Доля', 'c_hsr': 'HSR за неделю',
        'injuries': 'Травмы', 'i_count': 'Травм', 'i_count_sub': 'год назад {p}', 'i_days': 'Дней пропущено', 'i_days_sub': 'год назад {p}',
        'i_key': 'Пропущено игр ключевыми', 'i_key_sub': 'игроки с долей минут от {k}%', 'missed': 'Пропущенные игры',
        'c_region': 'Травма', 'c_games': 'Игр пропущено', 'still_out': 'ещё не вернулся', 'no_missed': 'Из-за травм игр не пропущено.',
        'staff': 'Работа штаба', 'staff_plan': 'Тренировочные дни за последние 8 недель (с {d}): нагрузка как в плане — {a}, выше плана — {h}, ниже — {l}. '
                 'Нагрузка дня в коридоре цели — {i}, частично — {m}, вне коридора — {o}.',
        'weekly': 'Нагрузка по неделям (на игрока)', 'c_week': 'Неделя', 'c_sess': 'Сессий', 'c_dist': 'Дистанция, км', 'c_hsr_m': 'HSR, м', 'c_rate': 'Опросник',
        'privacy': 'Без диагнозов и ответов опросника: только то, что видит роль директора.',
    },
    'en': {
        'title': "Sporting director's overview", 'period': 'Period {a} — {b}',
        't_avail': 'Available today', 't_avail_sub': 'of {n} in the squad', 't_out': 'Not training', 't_out_sub': 'modified: {n}',
        't_next': 'Next match', 't_next_sub': 'ready {r}, doubtful {d}', 't_none': 'not planned',
        't_u21': 'U21 minutes', 't_u21_sub': 'of all match minutes', 't_burden': 'Injury burden', 't_burden_sub': 'days per 1000 h; a year ago {p}',
        't_checkin': 'Questionnaire answers', 't_checkin_sub': 'last 4 weeks',
        'out_now': 'Who is out now', 'c_player': 'Player', 'c_why': 'Reason', 'c_status': 'Status', 'c_since': 'Since', 'c_back': 'Back',
        'nobody_out': 'Everyone is available.', 's_out': 'not training', 's_mod': 'modified',
        'reasons': {'injury': 'injury', 'illness': 'illness', 'load_management': 'load management', 'personal': 'personal',
                    'suspension': 'suspension', 'international': 'national team'},
        'minutes': 'Match minutes', 'minutes_hint': "Share of all team minutes ({g} games × 90). High-speed running per week is the mean of the last 4 weeks; "
                   "for players under {low}%, in brackets: how much of the regular starters' week ({ref} m).",
        'c_age': 'Age', 'c_apps': 'Games', 'c_min': 'Minutes', 'c_share': 'Share', 'c_hsr': 'HSR per week',
        'injuries': 'Injuries', 'i_count': 'Injuries', 'i_count_sub': 'a year ago {p}', 'i_days': 'Days lost', 'i_days_sub': 'a year ago {p}',
        'i_key': 'Games missed by key players', 'i_key_sub': 'players with {k}%+ of minutes', 'missed': 'Games missed',
        'c_region': 'Injury', 'c_games': 'Games missed', 'still_out': 'not back yet', 'no_missed': 'No games missed through injury.',
        'staff': 'Staff work', 'staff_plan': 'Training days in the last 8 weeks (from {d}): load as planned — {a}, above plan — {h}, below — {l}. '
                 'Day load within the target corridor — {i}, partly — {m}, outside — {o}.',
        'weekly': 'Load per week (per player)', 'c_week': 'Week', 'c_sess': 'Sessions', 'c_dist': 'Distance, km', 'c_hsr_m': 'HSR, m', 'c_rate': 'Questionnaire',
        'privacy': "No diagnoses or questionnaire answers: only what the director's role sees.",
    },
}


def _d(s: str | None) -> str:
    return date.fromisoformat(s).strftime('%d.%m') if s else '—'


def pdf(data: dict, club, lang: str) -> bytes:
    from reportlab.platypus import KeepTogether, Paragraph, Spacer

    lang = 'en' if lang.startswith('en') else 'ru'
    w = kit.TextsWords(lang, TEXTS, club)
    m = TEXTS[lang]
    reg = {**REGIONS['ru'], **REGIONS[lang]} if lang == 'ru' else {k: k.replace('_', ' ') for k in REGIONS['ru']} | REGIONS['en']
    st = kit.styles()
    width = kit.page_width()
    a, b = date.fromisoformat(data['from']), date.fromisoformat(data['to'])
    story = [kit.header(st, width, club.logo, w('title'), w('period', a=a.strftime('%d.%m.%Y'), b=b.strftime('%d.%m.%Y')), data['team'], club.name),
             Spacer(1, 8)]

    sq, mi, inj, sf = data['squad'], data['minutes'], data['injuries'], data['staff']
    out_n = sum(1 for o in sq['out'] if o['status'] == 'unavailable')
    mod_n = sum(1 for o in sq['out'] if o['status'] == 'modified')
    nm = sq['next_match']
    burden, prev_b = inj['now']['burden'], inj['last_year']['burden']
    story += [kit.tiles(st, width, [
        (w('t_avail'), str(max(0, sq['squad'] - out_n - mod_n)), w('t_avail_sub', n=sq['squad'])),
        (w('t_out'), str(out_n), w('t_out_sub', n=mod_n)),
        (w('t_next'), _d(nm['date']) if nm else '—', w('t_next_sub', r=nm['ready'], d=nm['doubtful']) if nm else w('t_none')),
        (w('t_u21'), f"{mi['u21_share']}%" if mi['u21_share'] is not None else '—', w('t_u21_sub')),
        (w('t_burden'), w.num(burden, 0) if burden is not None else '—', w('t_burden_sub', p=w.num(prev_b, 0) if prev_b is not None else '—')),
        (w('t_checkin'), f"{sf['checkin_rate_4w']}%" if sf['checkin_rate_4w'] is not None else '—', w('t_checkin_sub')),
    ]), Spacer(1, 10)]

    story += [Paragraph(w('out_now'), st['h2']), Spacer(1, 4)]
    if sq['out']:
        body = [[Paragraph(h, st['th']) for h in (w('c_player'), w('c_why'), w('c_status'), w('c_since'), w('c_back'))]]
        for o in sq['out']:
            why = m['reasons'].get(o['reason'], o['reason'] or '—')
            if o['region']:
                why += f" · {reg.get(o['region'], o['region'])}"
            body.append([Paragraph(o['name'], st['bold']), Paragraph(why, st['base']),
                         Paragraph(w('s_out') if o['status'] == 'unavailable' else w('s_mod'), st['base']),
                         Paragraph(_d(o['since']), st['base']), Paragraph(_d(o['expected_return']), st['base'])])
        story.append(kit.table(body, width, [0.28, 0.32, 0.16, 0.12, 0.12]))
    else:
        story.append(Paragraph(w('nobody_out'), st['base']))
    story.append(Spacer(1, 10))

    story += [Paragraph(w('minutes'), st['h2']), Spacer(1, 2),
              Paragraph(w('minutes_hint', g=mi['games'], low=mi['low_share'], ref=mi['starters_hsr_week'] or '—'), st['small']), Spacer(1, 4)]
    body = [[Paragraph(h, st['th'] if i < 1 else st['th_r']) for i, h in enumerate((w('c_player'), w('c_age'), w('c_apps'), w('c_min'), w('c_share'), w('c_hsr')))]]
    for r in mi['players']:
        hsr = w.num(r['hsr_week']) if r['hsr_week'] else '—'
        if r['hsr_vs_starters'] is not None and (r['share'] or 0) < mi['low_share'] and not r['gk']:
            color = '#9A6700' if r['hsr_vs_starters'] < 70 else '#1A7F37'
            hsr += f" <font color='{color}'>({r['hsr_vs_starters']}%)</font>"
        name = r['name'] + (' (GK)' if r['gk'] else '') + (' · U21' if r['u21'] else '')
        body.append([Paragraph(name, st['bold']), Paragraph(str(r['age'] or '—'), st['right']), Paragraph(str(r['apps']), st['right']),
                     Paragraph(w.num(r['minutes']), st['right']), Paragraph(f"{r['share']}%" if r['share'] is not None else '—', st['right']),
                     Paragraph(hsr, st['right'])])
    story += [kit.table(body, width, [0.36, 0.08, 0.08, 0.12, 0.12, 0.24]), Spacer(1, 10)]

    now, ly = inj['now'], inj['last_year']
    story += [KeepTogether([Paragraph(w('injuries'), st['h2']), Spacer(1, 4), kit.tiles(st, width, [
        (w('i_count'), str(now['time_loss']), w('i_count_sub', p=ly['time_loss'])),
        (w('i_days'), str(now['days_lost']), w('i_days_sub', p=ly['days_lost'])),
        (w('i_key'), str(inj['key_games_missed']), w('i_key_sub', k=mi['key_share'])),
    ])]), Spacer(1, 6)]
    if inj['games_missed']:
        body = [[Paragraph(h, st['th']) for h in (w('c_player'), w('c_region'), w('c_share'), w('c_games'))]]
        for r in inj['games_missed']:
            body.append([Paragraph(r['name'] + ('' if r['back'] else f" <font color='#9A6700'>· {w('still_out')}</font>"), st['bold']),
                         Paragraph(reg.get(r['region'], r['region']), st['base']),
                         Paragraph(f"{r['share']}%" if r['share'] is not None else '—', st['base']), Paragraph(str(r['games']), st['base'])])
        story.append(kit.table(body, width, [0.4, 0.3, 0.15, 0.15]))
    else:
        story.append(Paragraph(w('no_missed'), st['base']))
    story.append(Spacer(1, 10))

    pv, cr = sf['plan_verdicts'], sf['corridor']
    story += [KeepTogether([Paragraph(w('staff'), st['h2']), Spacer(1, 2),
              Paragraph(w('staff_plan', d=_d(sf['plan_from']), a=pv.get('as_planned', 0), h=pv.get('higher', 0), l=pv.get('lower', 0),
                          i=cr.get('in', 0), m=cr.get('mostly_in', 0), o=cr.get('off', 0)), st['base'])]), Spacer(1, 6),
              Paragraph(w('weekly'), st['bold']), Spacer(1, 2)]
    body = [[Paragraph(h, st['th'] if i < 1 else st['th_r']) for i, h in enumerate((w('c_week'), w('c_sess'), w('c_dist'), w('c_hsr_m'), w('c_rate')))]]
    for r in sf['weekly'][-12:]:
        body.append([Paragraph(_d(r['week']), st['base']), Paragraph(str(r['sessions']), st['right']), Paragraph(w.num(r['dist_km'], 1), st['right']),
                     Paragraph(w.num(r['hsr_m']), st['right']), Paragraph(f"{r['checkin_rate']}%" if r['checkin_rate'] is not None else '—', st['right'])])
    story += [kit.table(body, width, [0.28, 0.16, 0.2, 0.18, 0.18]), Spacer(1, 8), Paragraph(w('privacy'), st['small'])]
    return kit.build_pdf(story, w, w('title'), timezone.localtime().strftime('%d.%m.%Y %H:%M'))
