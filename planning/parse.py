"""
Reads a training plan written the way coaches write it, one line or a full plan-conspect:

    лёгкий рекавери-бег 60 мин
    разминка, рондо, 10 на 10 3 серии по 4 мин, стандарты
    Разминочная часть (15 мин): бег ЧСС не более 130 2 мин; квадраты 5х2 10х10м 10 мин; стретчинг 3 мин
    Основная часть: атака ворот 5х5+вратарь 1/2 поля 25 мин
    пауза 3 мин
    футбол 11х11 4х7 мин пауза 2 мин
    Заключительная: бег 2 мин, удары по воротам 2 серии 10 мин

into blocks: part (warm-up / main / final / gym), title, kind, format (8х8), pitch (40х30 м, 1/2 поля),
series × minutes, rest, total minutes, heart-rate cap. Nothing is required: what isn't found stays empty,
and the text itself is always kept.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

X = r'[хxх×*]'          # Russian х, Latin x, ×, *
NUM = r'\d+(?:[.,]\d+)?'

PART_HEADERS = [
    ('warm_up', r'разминк\w*|разминочн\w*(?:\s+част\w*)?|warm[\s-]?up'),
    ('main', r'основн\w*(?:\s+част\w*)?|main(?:\s+part)?'),
    ('final', r'заключительн\w*(?:\s+част\w*)?|заминк\w*|cool[\s-]?down'),
    ('gym', r'зал\b|тренаж[её]рн\w*(?:\s+зал\w*)?|gym'),
]
_HEAD = r'^\s*(?:\d+[.)]\s*)?(' + '|'.join(f'(?P<{k}>{p})' for k, p in PART_HEADERS) + r')'
HEADER_RE = re.compile(_HEAD + r'\s*(?:\(\s*(?P<hmin>\d+)\s*мин\w*\s*\)|(?P<hmin2>\d+)\s*мин\w*)?\s*[:\-—.]?\s*', re.I)
# a heading: "Основная часть:", "Разминка (15 мин)", "Заключительная —" or the word alone on its line
SECTION_RE = re.compile(_HEAD + r'\s*(?:\(\s*(?P<hmin>\d+)\s*мин\w*\s*\)\s*[:\-—.]?|(?P<hmin2>\d+)\s*мин\w*\s*[:\-—]|[:\-—]|$)\s*', re.I)

KINDS = [   # first match wins, order matters
    ('gym', r'зал\b|тренаж|станци|штанг|силов\w* (?:трен|работ)'),
    ('set_pieces', r'стандарт|угловы|штрафн\w* удар'),
    ('shooting', r'удар\w* по ворот|завершени|удары'),
    ('rondo', r'рондо|квадрат|rondo'),
    ('game', r'\bигр\w*|футбол|двусторон'),
    ('possession', r'владени|possession'),
    ('duels', r'единоборств|1\s*' + X + r'\s*1'),
    ('speed', r'спринт|ускорени|скорост|рывк'),
    ('tactical', r'атак|оборон|прессинг|позицион|тактик|стенк'),
    ('technique', r'техник|передач|пас\b|ведени|контрол'),
    ('stretching', r'стретч|растяж|stretch'),
    ('cooldown', r'заминк|cool[\s-]?down'),
    ('warm_up', r'разминк|разминочн|warm[\s-]?up'),
    ('running', r'\bбег\b|бег\w*|кросс|рекавери|recovery|jog'),
    ('activation', r'активац|оруу?|\bору\b|мобилиз|профилакт'),
]
KINDS = [(k, re.compile(p, re.I)) for k, p in KINDS]

RE_SERIES_MIN = re.compile(r'(\d+)\s*' + X + r'\s*(' + NUM + r')\s*мин', re.I)            # 4х7 мин
RE_SERIES_BY = re.compile(r'(\d+)\s*сери\w*(?:\s+по\s+(' + NUM + r')\s*мин)?', re.I)       # 3 серии (по 4 мин)
RE_TIME = re.compile(r'врем\w*\s*[:\-]?\s*(' + NUM + r')\s*мин', re.I)                       # ВРЕМЯ: 25мин
RE_MIN = re.compile(r'(?<![\d' + X[1:-1] + r'])(' + NUM + r')\s*(?:мин|минут|min)\w*', re.I)
RE_REST = re.compile(r'(?:пауз\w*|отдых\w*)[^\d]{0,25}?(' + NUM + r')\s*(мин|сек)', re.I)
RE_FMT = re.compile(r'(?<![\d/])(\d{1,2})\s*' + X + r'\s*(\d{1,2})(?:\s*' + X + r'\s*\d{1,2})*'
                    r'(?!\d|\s*(?:мин|сек|м\b|м(?=\s|$|[,.;)])|метр|min|m\b))'
                    r'(\s*\+\s*(?:\d+\s*)?(?:вр\w*|вратар\w*|gk|джокер\w*|нейтрал\w*|\d+))?', re.I)
RE_AREA = re.compile(r'(\d{1,3})\s*' + X + r'\s*(\d{1,3})\s*(?:м\b|м(?=\s|$|[,.;)])|метр)', re.I)
RE_AREA_WORDS = re.compile(r'(1/2|2/3|3/4|1/3|1/4|половин\w*|полное|всё|все|стандартн\w*|треть|две трети|четверт\w*)\s+пол\w*|'
                           r'от штрафн\w* до штрафн\w*|штрафн\w* площад\w*', re.I)
RE_HR = re.compile(r'(?:чсс|пульс)\D{0,20}?(\d{3})', re.I)
RE_CLOCK = re.compile(r'(\d{1,2})[.:](\d{2})\s*[-–—]\s*(\d{1,2})[.:](\d{2})')
STARTS_FMT = re.compile(r'^\s*\d{1,2}\s*' + X + r'\s*\d{1,2}(?!\d|\s*(?:мин|сек|м\b))', re.I)
RE_REST_ONLY = re.compile(r'^\s*(?:пауз\w*|отдых\w*)\b', re.I)

# a chunk that continues the previous one rather than starting a new drill
CONTINUES = re.compile(r'^\s*(?:\d|\*|/|не\b|без\b|по\b|в\b|с\b|со\b|на\b|до\b|через\b|после\b|каждые?\b|чсс|пульс|касан|размер)', re.I)


@dataclass
class Block:
    part: str
    text: str
    fixed: bool = field(default=False, repr=False)
    title: str = ''
    kind: str = ''
    fmt: str = ''
    area: str = ''
    series: int | None = None
    rep_min: float | None = None
    rest_min: float | None = None
    minutes: float | None = None
    hr_max: int | None = None
    extra: dict = field(default_factory=dict)

    def as_dict(self):
        d = asdict(self)
        d.pop('fixed')
        return d


def _f(s: str) -> float:
    return float(s.replace(',', '.'))


def _normalize(text: str) -> str:
    t = text.replace('\r', '')
    t = re.sub(r'(?<![хx×\d])(\d+)\s+на\s+(\d+)(?![\dхx×]|\s*м)', r'\1х\2', t, flags=re.I)   # 10 на 10 → 10х10, not «8х8 на 40х30м»
    t = re.sub(r'(\d)\s*[x×]\s*(\d)', r'\1х\2', t)                            # Latin x → х
    return t


def _chunks(line: str) -> list[str]:
    """Split a line into drills: ';', 'потом', 'затем', '→', numbered items and commas (when the comma starts a new drill)."""
    parts = re.split(r';|\s(?:потом|затем|далее|после этого)\s|→|(?:^|\s)\d+\.\s*(?=[А-ЯЁA-Zа-яё])', line, flags=re.I)
    out = []
    for p in parts:
        if not p or not p.strip():
            continue
        for c in p.split(','):
            if not c.strip():
                continue
            if out and CONTINUES.match(c) and not STARTS_FMT.match(c):
                out[-1] += ',' + c
            else:
                out.append(c)
    return [c.strip(' .-—:*\t') for c in out if c.strip(' .-—:*\t')]


def _title(text: str) -> str:
    words = re.split(r'\s+', re.sub(r'[*(].*$', '', text).strip())
    keep = []
    for w in words:
        if re.match(r'^\d', w) or re.match(r'^(?:по|чсс|пульс|время|пауза)$', w, re.I):
            break
        keep.append(w)
        if len(keep) == 5:
            break
    t = ' '.join(keep).strip(' ,.:;-—')
    return t[:1].upper() + t[1:] if t else ''


def read_block(text: str, part: str) -> Block:
    b = Block(part=part, text=text.strip())
    low = b.text.lower()
    for kind, rx in KINDS:
        if rx.search(low):
            b.kind = kind
            break
    if m := RE_REST.search(low):
        b.rest_min = round(_f(m.group(1)) / (60 if m.group(2) == 'сек' else 1), 1)
    rest_span = m.span() if m else None
    if m := RE_SERIES_MIN.search(low):
        b.series, b.rep_min = int(m.group(1)), _f(m.group(2))
    elif m := RE_SERIES_BY.search(low):
        b.series = int(m.group(1))
        b.rep_min = _f(m.group(2)) if m.group(2) else None
    if m := RE_TIME.search(low):
        b.minutes = _f(m.group(1))
    elif m := RE_CLOCK.search(low):
        a, z = int(m.group(1)) * 60 + int(m.group(2)), int(m.group(3)) * 60 + int(m.group(4))
        b.minutes = float(z - a) if z > a else None
        b.extra['time'] = m.group(0)
    elif b.series and b.rep_min:
        b.minutes = round(b.series * b.rep_min + (b.series - 1) * (b.rest_min or 0), 1)
    else:
        mins = [_f(m.group(1)) for m in RE_MIN.finditer(low) if not (rest_span and rest_span[0] <= m.start() < rest_span[1])]
        if mins:
            b.minutes = max(mins)
    if m := RE_FMT.search(b.text):
        fmt = re.sub(r'\s+', '', m.group(0)).replace('x', 'х').replace('×', 'х')
        b.fmt = re.sub(r'(?i)\+(\d*)(вр\w*|вратар\w*|gk)', lambda g: f'+{g.group(1)}ВР', fmt)
        if b.kind in ('', 'technique', 'tactical'):
            b.kind = 'game'
    if m := RE_AREA.search(low):
        if b.kind == 'speed' and int(m.group(1)) <= 12:          # 6х30 м: six sprints of 30 m, not a pitch
            b.fmt = f'{m.group(1)}×{m.group(2)} м'
        else:
            b.area = f'{m.group(1)}х{m.group(2)} м'
    elif m := RE_AREA_WORDS.search(low):
        b.area = m.group(0)
    if m := RE_HR.search(low):
        b.hr_max = int(m.group(1))
    b.title = _title(b.text) or (b.fmt and f'Игра {b.fmt}') or ('Тренажёрный зал' if b.kind == 'gym' else '')
    if b.fmt and b.title and len(b.title.split()) <= 2 and b.fmt not in b.title:      # «Игра» → «Игра 8х8+ВР»
        b.title = f'{b.title} {b.fmt}'
    return b


def parse(text: str) -> list[Block]:
    blocks: list[Block] = []
    part, saw_header = None, False
    for raw in _normalize(text or '').split('\n'):
        line = raw.strip()
        if not line:
            continue
        m = SECTION_RE.match(line)
        if m and m.group(1):
            part = next(k for k, _ in PART_HEADERS if m.group(k))
            saw_header = True
            rest = line[m.end():]
            if not rest.strip():
                hmin = m.group('hmin2')
                if hmin:                                  # "Разминка 15 мин:" and nothing else
                    blocks.append(Block(part=part, text=line, title=_title(line), kind=part if part != 'main' else '',
                                        minutes=float(hmin), fixed=True))
                continue
            line = rest
        for chunk in _chunks(line):
            if RE_REST_ONLY.match(chunk) and blocks:                     # "пауза 3 мин" belongs to the drill before
                rest_block = read_block(chunk, 'main')
                if blocks[-1].rest_min is None:
                    blocks[-1].rest_min = rest_block.rest_min or rest_block.minutes
                continue
            b = read_block(chunk, part or 'main')
            hdr = HEADER_RE.match(chunk)
            if hdr and hdr.group(1):                                    # "разминка", "заминка 10 мин" as an item
                b.part = next(k for k, _ in PART_HEADERS if hdr.group(k))
                b.fixed = True
                if b.part == 'final' and not b.kind:
                    b.kind = 'cooldown'
            elif b.kind == 'gym' and part is None:
                b.part, b.fixed = 'gym', True
            elif part is not None:
                b.fixed = True
            blocks.append(b)
    _guess_parts(blocks)
    return blocks


def _guess_parts(blocks: list[Block]) -> None:
    """No headers: easy work before the first real drill is the warm-up, easy work after the last one is the final part."""
    easy = {'running', 'stretching', 'activation', 'warm_up', 'rondo', 'technique', 'cooldown'}
    hard = [i for i, b in enumerate(blocks) if b.kind not in easy and b.part != 'gym']
    if not hard:
        return
    for i, b in enumerate(blocks):
        if b.fixed or b.part == 'gym':
            continue
        if i < hard[0] and b.kind in easy:
            b.part = 'warm_up'
        elif i > hard[-1] and b.kind in ('running', 'stretching', 'activation', 'cooldown'):
            b.part = 'final'


def total_minutes(blocks: list[Block]) -> float | None:
    mins = [b.minutes for b in blocks if b.minutes and b.part != 'gym']
    return sum(mins) if mins else None
