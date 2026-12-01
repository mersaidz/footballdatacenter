"""
Demo training plans, so the Plan screen can be shown on test data.

  python manage.py plans --demo [--club demo] [--week 2026-11-09]   plans for the week of the last session (or the one given)
  python manage.py plans --clear-demo [--club demo]

Plans are written from the day's match-day code, the way a staff writes them, and marked as demo.
"""
from datetime import date, timedelta

from django.core.management.base import BaseCommand, CommandError

from clubs.models import Club, Team
from football.models import TrainingSession
from planning.models import TrainingPlan
import re

from planning.services import drill_periods, save_blocks

MARK = '[демо]'
TEMPLATES = [   # (md code prefix, kind, load, focus, tasks, text, note for players)
    ('MD+1', 'recovery', 'recovery', 'восстановительная', 'Восстановление после матча, добор нагрузки запасным',
     'Основная (игравшие 60+): бег ЧСС до 130 20 мин, стретчинг 15 мин, бассейн\n'
     'Компенсаторная (запасные): разминка 10 мин, игра 6х6 40х30м 4х4 мин пауза 1 мин, спринты 6х30м', 'Сбор за 30 минут, восстановительная форма'),
    ('MD+2', 'training', 'medium', 'смешанная', 'Втягивание в микроцикл',
     'Разминка 15 мин: бег, активация, рондо 5х2 10х10м\nОсновная: владение 7х7+3 35х30м 4х5 мин пауза 2 мин; удары по воротам 10 мин\nЗаключительная: заминка 5 мин', ''),
    ('MD-6', 'training', 'medium', 'смешанная', 'Втягивание в микроцикл',
     'Разминка 15 мин: бег ЧСС до 140, рондо 4х2\nОсновная: техника передач 10 мин; игра 6х6+ВР 40х35м 4х5 мин пауза 2 мин\nЗаключительная: стретчинг 10 мин', ''),
    ('MD-5', 'training', 'high', 'скоростно-силовая', 'Развитие скоростно-силовых качеств, единоборства',
     'Зал 9.00-9.40 силовая круговая 10 станций\nРазминка 15 мин: бег, активация, рондо 5х2\nОсновная: единоборства 1х1 22х18м 6х1 мин пауза 1 мин; игра 8х8+ВР 50х40м 4х6 мин пауза 2 мин\nЗаключительная: удары по воротам 10 мин', ''),
    ('MD-4', 'training', 'high', 'скоростно-силовая', 'Интенсивная работа на ограниченных площадках',
     'Разминка 15 мин: бег, рондо 5х2 10х10м\nОсновная: игра 4х4+джокеры 30х25м 6х3 мин пауза 2 мин; игра 8х8+ВР 1/2 поля 4х6 мин пауза 2 мин; спринты 6х30м\nЗаключительная: заминка 5 мин', ''),
    ('MD-3', 'training', 'high', 'тактическая', 'Групповые взаимодействия в атаке и обороне',
     'Разминка 15 мин: бег ЧСС до 130, рондо 4х2, техника передач\nОсновная: атака ворот 5х5+вратарь 1/2 поля 20 мин; футбол 11х11 3х10 мин пауза 3 мин\nЗаключительная: стандарты 10 мин', ''),
    ('MD-2', 'training', 'medium', 'тактическая', 'Игра против схемы соперника',
     'Разминка 12 мин: бег, рондо 5х2\nОсновная: позиционная атака 10х8 1/2 поля 20 мин; игра 9х9 60х50м 3х8 мин пауза 2 мин\nЗаключительная: удары по воротам 10 мин', ''),
    ('MD-1', 'training', 'low', 'скоростная', 'Активация перед матчем, стандарты',
     'Разминка 10 мин: активация, рондо 5х2 2х5 мин\nОсновная: спринты 6х20м; стандарты 15 мин; игра 5х5 короткая 3х3 мин пауза 1 мин\nЗаключительная: заминка 5 мин', 'Завтра матч: сбор и выезд по графику'),
]


WORDS = [(r'warm\s*up|activation', 'Разминка'), (r'running|run\b', 'Бег'), (r'rondo', 'Рондо'), (r'passing', 'Передачи'),
         (r'possession', 'Владение'), (r'offensive|attack', 'Атака'), (r'build\s*up', 'Построение атаки'), (r'transition', 'Переходы'),
         (r'game|ssg|match', 'Игра'), (r'finish|shoot|cross', 'Удары по воротам'), (r'set\s*piece', 'Стандарты'),
         (r'sprint|speed', 'Спринты'), (r'top\s*up', 'Добор'), (r'cool', 'Заминка'), (r'return to play|rehab', None)]


def conspect(session) -> str:
    """A demo plan written from what OpenField recorded, the way a coach would put it in Russian."""
    periods = drill_periods(session)
    if not periods:
        return ''
    lines = {'warm_up': [], 'main': [], 'final': []}
    for i, p in enumerate(periods):
        name = (p.name or '').replace('_', ' ')
        word = next((ru for rx, ru in WORDS if re.search(rx, name, re.I)), 'Упражнение')
        if word is None:
            continue
        fmt = re.search(r'(\d+)\s*v\s*(\d+)(\s*\+\s*\d*\s*gks?)?', name, re.I)
        area = re.search(r'(\d+)\s*x\s*(\d+)\s*m', name, re.I)
        pitch = re.search(r'full\s*pitch|2-3\s*pitch|half', name, re.I)
        mins = round((p.end - p.start).total_seconds() / 60)
        item = word
        if fmt:
            item += f' {fmt.group(1)}х{fmt.group(2)}' + ('+ВР' if fmt.group(3) else '')
        if area:
            item += f' {area.group(1)}х{area.group(2)}м'
        elif pitch:
            g = pitch.group(0).lower()
            item += ' всё поле' if 'full' in g else ' 2/3 поля' if '2-3' in g else ' 1/2 поля'
        item += f' {mins} мин'
        part = 'warm_up' if i < 2 and word in ('Разминка', 'Бег', 'Рондо', 'Передачи') else \
               'final' if word in ('Добор', 'Заминка', 'Стандарты') and i >= len(periods) - 2 else 'main'
        if lines[part] and lines[part][-1].split(' ')[0] == item.split(' ')[0] and item.split(' ')[0] in ('Рондо', 'Передачи'):
            continue                                       # a drill split into two OpenField periods: once in the plan
        lines[part].append(item)
    head = {'warm_up': 'Разминка', 'main': 'Основная', 'final': 'Заключительная'}
    return '\n'.join(f"{head[k]}: {', '.join(v)}" for k, v in lines.items() if v)


class Command(BaseCommand):
    help = 'Demo training plans for one week (or remove them).'

    def add_arguments(self, parser):
        parser.add_argument('--club', default='demo')
        parser.add_argument('--demo', action='store_true')
        parser.add_argument('--clear-demo', action='store_true')
        parser.add_argument('--week', help='Any day of the week (YYYY-MM-DD); default: the week of the last session')

    def handle(self, *args, **o):
        club = Club.objects.filter(slug=o['club']).first()
        if club is None:
            raise CommandError(f"No club with slug '{o['club']}'.")
        team = Team.objects.filter(club=club, is_own=True).order_by('pk').first()
        if team is None:
            raise CommandError('The club has no own team.')
        if o['clear_demo']:
            qs = TrainingPlan.objects.filter(team=team, notes__startswith=MARK)
            n = qs.count()
            qs.delete()
            self.stdout.write(f'Removed demo plans: {n}')
            return
        if not o['demo']:
            raise CommandError('Use --demo or --clear-demo.')
        if o['week']:
            day = date.fromisoformat(o['week'])
        else:
            last = TrainingSession.objects.filter(team=team).order_by('-start').first()
            if last is None:
                raise CommandError('No sessions yet.')
            day = last.start.date()
        monday = day - timedelta(day.weekday())
        made = 0
        for d in (monday + timedelta(i) for i in range(7)):
            if TrainingPlan.objects.filter(team=team, date=d).exists():
                continue
            sessions = list(TrainingSession.objects.filter(team=team, start__date=d).order_by('start'))
            match = next((s for s in sessions if s.session_type == 'match'), None)
            first = sessions[0] if sessions else None
            common = dict(club=club, team=team, date=d, notes=f'{MARK} пример плана', stage='competitive',
                          start_time=first.start.astimezone().time().replace(second=0, microsecond=0) if first else None,
                          place='Основное поле' if sessions else '')
            if match:
                plan = TrainingPlan.objects.create(kind='match', md_code='MD', text='', player_note='Сбор за 90 минут до начала', **common)
            elif not sessions:
                plan = TrainingPlan.objects.create(kind='rest', md_code='', text='', player_note='Выходной', **common)
            elif text := conspect(max(sessions, key=lambda s: s.loads.count())):
                md = (first.md_code or '').upper()
                tpl = next((t for t in TEMPLATES if md.startswith(t[0])), TEMPLATES[1])
                plan = TrainingPlan.objects.create(kind=tpl[1], md_code=first.md_code, load=tpl[2], focus=tpl[3], tasks=tpl[4],
                                                   text=text, player_note=tpl[6], **common)
            else:
                md = (first.md_code or '').upper()
                tpl = next((t for t in TEMPLATES if md.startswith(t[0])), TEMPLATES[1])
                _, kind, load, focus, tasks, text, note = tpl
                plan = TrainingPlan.objects.create(kind=kind, md_code=first.md_code, load=load, focus=focus, tasks=tasks,
                                                   text=text, player_note=note, **common)
            save_blocks(plan)
            made += 1
        self.stdout.write(f'Demo plans for {monday:%d.%m}–{monday + timedelta(6):%d.%m.%Y}: {made}')
