"""
The plan of a period as an Excel workbook: one row per day (plan and what OpenField measured), one row per drill,
and a month-by-month summary. Text the staff wrote stays as written, so the file is the club's season archive.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date

from django.utils.translation import get_language

from reports import kit

from . import parse as P
from . import services as svc
from .models import TrainingPlan

T = {
    'ru': {
        'days': 'План по дням', 'drills': 'Упражнения', 'months': 'По месяцам', 'title': 'План тренировок {a} — {b}',
        'date': 'Дата', 'wd': 'День', 'md': 'Код дня', 'kind': 'Тип', 'time': 'Начало', 'place': 'Место', 'stage': 'Этап',
        'load': 'Нагрузка (план)', 'focus': 'Направленность', 'tasks': 'Задачи', 'text': 'План (как написан)', 'minutes': 'Минут на поле (план)',
        'notes': 'Заметки штаба', 'player_note': 'Для игроков', 'f_minutes': 'Минут (факт)', 'f_load': 'Нагрузка (факт)', 'f_verdict': 'К плану',
        'f_in': 'Игроков в коридоре', 'f_dist': 'Дистанция, % матча', 'f_hsr': 'HSR, % матча', 'f_spr': 'Спринт, % матча', 'f_ad': 'Уск.+торм., % матча',
        'part': 'Часть', 'drill': 'Упражнение', 'bkind': 'Вид работы', 'fmt': 'Формат', 'area': 'Площадка', 'series': 'Серии', 'rep': 'Мин в серии',
        'rest': 'Пауза, мин', 'bmin': 'Мин (план)', 'hr': 'ЧСС до', 'of': 'В OpenField', 'of_min': 'Мин (факт)', 'm_min': 'м/мин', 'hsr_min': 'HSR м/мин',
        'ad_min': 'Уск.+торм./мин', 'no_gps': 'без GPS', 'month': 'Месяц', 'trainings': 'Тренировок', 'recovery': 'Восстановлений', 'matches': 'Матчей',
        'rest_days': 'Выходных', 'pitch_min': 'Минут на поле (план)',
        'kinds': {'training': 'Тренировка', 'recovery': 'Восстановление', 'match': 'Матч', 'rest': 'Выходной', 'other': 'Другое'},
        'stages': {'preparatory': 'Подготовительный', 'special': 'Специально-подготовительный', 'competitive': 'Соревновательный', 'transition': 'Переходный'},
        'loads': {'recovery': 'восстановительная', 'low': 'малая', 'medium': 'средняя', 'high': 'большая', 'max': 'максимальная'},
        'verdicts': {'as_planned': 'как в плане', 'higher': 'выше плана', 'lower': 'ниже плана'},
        'parts': {'warm_up': 'разминка', 'main': 'основная', 'final': 'заключительная', 'gym': 'зал'},
        'bkinds': {'game': 'игра', 'rondo': 'рондо', 'possession': 'владение', 'duels': 'единоборства', 'speed': 'скорость',
                   'tactical': 'тактика', 'technique': 'техника', 'stretching': 'стретчинг', 'running': 'бег', 'activation': 'активация',
                   'set_pieces': 'стандарты', 'shooting': 'удары', 'gym': 'зал', 'warm_up': 'разминка', 'cooldown': 'заминка',
                   'yoga': 'йога', 'mobility': 'мобилити', 'pool': 'бассейн', 'procedures': 'процедуры', 'theory': 'теория', 'other': 'другое'},
    },
    'en': {
        'days': 'Plan by day', 'drills': 'Drills', 'months': 'By month', 'title': 'Training plan {a} — {b}',
        'date': 'Date', 'wd': 'Day', 'md': 'Day code', 'kind': 'Type', 'time': 'Start', 'place': 'Place', 'stage': 'Stage',
        'load': 'Load (plan)', 'focus': 'Focus', 'tasks': 'Goals', 'text': 'Plan (as written)', 'minutes': 'Pitch minutes (plan)',
        'notes': 'Staff notes', 'player_note': 'For players', 'f_minutes': 'Minutes (measured)', 'f_load': 'Load (measured)', 'f_verdict': 'Against plan',
        'f_in': 'Players in corridor', 'f_dist': 'Distance, % of match', 'f_hsr': 'HSR, % of match', 'f_spr': 'Sprint, % of match', 'f_ad': 'Acc+Dec, % of match',
        'part': 'Part', 'drill': 'Drill', 'bkind': 'Kind of work', 'fmt': 'Format', 'area': 'Pitch', 'series': 'Series', 'rep': 'Min per series',
        'rest': 'Rest, min', 'bmin': 'Min (plan)', 'hr': 'HR cap', 'of': 'In OpenField', 'of_min': 'Min (measured)', 'm_min': 'm/min', 'hsr_min': 'HSR m/min',
        'ad_min': 'Acc+Dec/min', 'no_gps': 'no GPS', 'month': 'Month', 'trainings': 'Sessions', 'recovery': 'Recovery days', 'matches': 'Matches',
        'rest_days': 'Days off', 'pitch_min': 'Pitch minutes (plan)',
        'kinds': {'training': 'Training', 'recovery': 'Recovery', 'match': 'Match', 'rest': 'Day off', 'other': 'Other'},
        'stages': {'preparatory': 'Preparatory', 'special': 'Special preparatory', 'competitive': 'Competitive', 'transition': 'Transition'},
        'loads': {'recovery': 'recovery', 'low': 'low', 'medium': 'medium', 'high': 'high', 'max': 'maximal'},
        'verdicts': {'as_planned': 'as planned', 'higher': 'above plan', 'lower': 'below plan'},
        'parts': {'warm_up': 'warm-up', 'main': 'main', 'final': 'final', 'gym': 'gym'},
        'bkinds': {'set_pieces': 'set pieces', 'warm_up': 'warm-up', 'cooldown': 'cool-down', 'tactical': 'tactics'},
    },
}
WEEKDAYS = {'ru': 'пн вт ср чт пт сб вс'.split(), 'en': 'Mon Tue Wed Thu Fri Sat Sun'.split()}


def workbook(team, start: date, end: date, with_fact: bool = True) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment

    lang = 'en' if (get_language() or 'ru').startswith('en') else 'ru'
    w = T[lang]
    plans = list(TrainingPlan.objects.filter(team=team, date__gte=start, date__lte=end).prefetch_related('blocks').order_by('date', 'start_time'))
    days, drills = [], []
    months = defaultdict(lambda: defaultdict(float))
    for p in plans:
        blocks = list(p.blocks.all())
        f = svc.fact(p, blocks) if with_fact and p.kind not in ('rest',) else None
        m = (f or {}).get('day') and f['day']['vs_match']
        pct = lambda k: m['measures'][k]['pct'] if m and m.get('ready') else None   # noqa: E731
        days.append([p.date, WEEKDAYS[lang][p.date.weekday()], p.md_code, w['kinds'].get(p.kind, p.kind),
                     p.start_time.strftime('%H:%M') if p.start_time else None, p.place, w['stages'].get(p.stage, p.stage),
                     w['loads'].get(p.load, p.load), p.focus, p.tasks, p.text, svc.planned_minutes(blocks), p.notes, p.player_note,
                     f['minutes'] if f else None, w['loads'].get(f['load'], f['load']) if f and f['load'] else None,
                     w['verdicts'].get(f['verdict']) if f and f['verdict'] else None,
                     f"{m['in']}/{m['players']}" if m and m.get('ready') and m['players'] else None,
                     pct('dist'), pct('hsr'), pct('spr'), pct('ad')])
        rows = (f or {}).get('blocks') or []
        for i, b in enumerate(blocks):
            per = rows[i]['period'] if i < len(rows) else None
            drills.append([p.date, p.md_code, w['parts'].get(b.part, b.part), b.title or b.text, w['bkinds'].get(b.kind, b.kind) or None, b.fmt, b.area, b.series,
                           float(b.rep_min) if b.rep_min else None, float(b.rest_min) if b.rest_min else None,
                           float(b.minutes) if b.minutes else None, b.hr_max,
                           w['no_gps'] if P.not_tracked(b) else (per['name'] if per else None),
                           per['minutes'] if per else None, per['m_min'] if per else None, per['hsr_min'] if per else None,
                           per['ad_min'] if per else None])
        key = p.date.strftime('%Y-%m')
        months[key][p.kind] += 1
        months[key]['pitch'] += svc.planned_minutes(blocks) or 0

    wb = Workbook()
    head = [w[k] for k in ('date', 'wd', 'md', 'kind', 'time', 'place', 'stage', 'load', 'focus', 'tasks', 'text', 'minutes', 'notes',
                           'player_note')]
    if with_fact:
        head += [w[k] for k in ('f_minutes', 'f_load', 'f_verdict', 'f_in', 'f_dist', 'f_hsr', 'f_spr', 'f_ad')]
    else:
        days = [r[:14] for r in days]
    ws = kit.sheet(wb, w['days'], head, days, first=True,
                   caption=w['title'].format(a=start.strftime('%d.%m.%Y'), b=end.strftime('%d.%m.%Y')) + f' · {team.club.name}', wide_col=11)
    for row in ws.iter_rows(min_row=4, max_row=ws.max_row):
        row[0].number_format = 'DD.MM.YYYY'
        for c in (9, 10, 12):                                         # tasks, plan, notes wrap
            if c < len(row):
                row[c].alignment = Alignment(wrap_text=True, vertical='top')
    for col, width in (('J', 30), ('K', 60), ('M', 30), ('N', 24)):
        ws.column_dimensions[col].width = width
    ws.freeze_panes = 'C4'
    ds = kit.sheet(wb, w['drills'], [w[k] for k in ('date', 'md', 'part', 'drill', 'bkind', 'fmt', 'area', 'series', 'rep', 'rest', 'bmin', 'hr',
                                                    'of', 'of_min', 'm_min', 'hsr_min', 'ad_min')], drills, wide_col=4)
    for row in ds.iter_rows(min_row=2, max_row=ds.max_row):
        row[0].number_format = 'DD.MM.YYYY'
    ds.column_dimensions['M'].width = 36
    ds.freeze_panes = 'B2'
    kit.sheet(wb, w['months'], [w['month'], w['trainings'], w['recovery'], w['matches'], w['rest_days'], w['pitch_min']],
              [[k, int(v['training']), int(v['recovery']), int(v['match']), int(v['rest']), round(v['pitch'])] for k, v in sorted(months.items())],
              wide_col=1)
    return kit.xlsx_bytes(wb)
