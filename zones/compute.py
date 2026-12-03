"""
The arithmetic of the Pitch Zone Analysis template, on timestamps instead of row numbers.

A point is (t epoch s, v m/s, lat, lon). Each 10 Hz sample stands for 0.1 s, so distance = v × 0.1 (as in the
template); a gap in the data therefore adds nothing instead of shifting the halves. Positions are projected on
the pitch from three corners; zones are seen from the team's side, attacking left → right, the 2nd half turned
round; left/right channels are from the attacking player's point of view. Points without a position (0, 0) count
in the halves but in no zone ("no_gps").
"""
from __future__ import annotations

from collections import defaultdict
from statistics import mean

SAMPLE_S = 0.1
THIRDS = ('def', 'mid', 'att')
CHANNELS = ('left', 'central', 'right')
KICKOFF_S = 10          # the first seconds of a half: everyone in his own half
CLEAR_M = 4             # the team's mean must sit this far from halfway to be read


def project(g: dict, bl_lat: float, bl_lon: float, lat: float, lon: float) -> tuple[float, float]:
    """(x along the touchline from BL towards BR, y across from BL towards TL), metres."""
    de, dn = (lon - bl_lon) * g['kx'], (lat - bl_lat) * 110574.0
    return (de * g['le'] + dn * g['ln']) / g['length'], (de * g['we'] + dn * g['wn']) / g['width']


def half_of(t: float, halves: list[tuple[float, float]]) -> int:
    for i, (a, b) in enumerate(halves, start=1):
        if a <= t < b:
            return i
    return 0


def attack_from_kickoff(xs_by_half: dict[int, list[float]], length: float) -> tuple[str | None, bool]:
    """
    xs_by_half: raw x of every player in the first seconds of each half. The team stands in its own half, so it
    attacks away from it. Returns ('br'|'bl' for the 1st half, checked = the 2nd half confirms the switch).
    """
    def side(xs):
        if len(xs) < 20:
            return None
        m = mean(xs) - length / 2
        return None if abs(m) < CLEAR_M else ('br' if m < 0 else 'bl')     # own half at BL → attacks towards BR
    first, second = side(xs_by_half.get(1, [])), side(xs_by_half.get(2, []))
    if first:
        return first, second is not None and second != first
    if second:
        return ('bl' if second == 'br' else 'br'), False
    return None, False


def attack_from_goalkeeper(gk_xs_first_half: list[float], length: float) -> str | None:
    if len(gk_xs_first_half) < 600:              # a minute of data at least
        return None
    m = mean(gk_xs_first_half) - length / 2
    return None if abs(m) < 15 else ('br' if m < 0 else 'bl')


def zones(points, halves, g: dict, bl: tuple[float, float], attack_first: str, hsr_kmh: float, sprint_kmh: float) -> dict:
    L, W = g['length'], g['width']
    out = {k: defaultdict(float) for k in ('dist', 'hsr', 'spr')}
    rows = no_gps = 0
    for t, v, lat, lon in points:
        h = half_of(t, halves)
        if not h or v is None:
            continue
        rows += 1
        d = max(0.0, v) * SAMPLE_S
        kmh = v * 3.6
        kinds = ['dist'] + (['hsr'] if kmh >= hsr_kmh else []) + (['spr'] if kmh >= sprint_kmh else [])
        keys = ['total', f'half{h}']
        if not lat and not lon:
            no_gps += 1
            keys.append('no_gps')
        else:
            x, y = project(g, bl[0], bl[1], lat, lon)
            towards_br = (h % 2 == 1) == (attack_first == 'br')              # halves 1 and 3 one way, 2 and 4 the other
            xa = x if towards_br else L - x
            ya = (1 if towards_br else -1) * (1 if g['tl_left'] else -1) * (y - W / 2) + W / 2
            third = THIRDS[0 if xa < L / 3 else 1 if xa < 2 * L / 3 else 2]
            channel = 'left' if ya >= 2 * W / 3 else 'central' if ya >= W / 3 else 'right'
            keys += ['own' if xa < L / 2 else 'opp', third, channel, f'{channel}_{third}']
        for kind in kinds:
            for k in keys:
                out[kind][k] += d
    return {'values': {kind: {k: round(v, 1) for k, v in vals.items()} for kind, vals in out.items()}, 'rows': rows, 'no_gps_rows': no_gps}
