#!/usr/bin/env python3
"""
Export one player's 10 Hz OpenField sensor data for one activity as a CSV, plus a summary
(periods, OpenField totals per period, venue, gaps in the data).

    python3 scripts/openfield_sensor_export.py --date 2026-08-16 --name rebordosa
    python3 scripts/openfield_sensor_export.py --date 2026-08-16 --name rebordosa --athlete "Surname"

Standard library only, reads OPENFIELD_API_TOKEN / OPENFIELD_REGION from .env. Read-only:
GET requests plus POST /stats (a query). The token is never printed or saved.

Picks an outfield player (not a goalkeeper) who played the whole of 1st Half and 2nd Half,
unless --athlete names one. No gap is filled and nothing is interpolated.

Writes to "Claude outputs/openfield-sensor/":
  <date>_<player>_10hz.csv   Timestamp, Velocity, Latitude, Longitude [, Heart Rate, Player Load, HDOP, #Sats]
  <date>_<player>_summary.json
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOSTS = {'eu': 'https://connect-eu.catapultsports.com/api/v6', 'us': 'https://connect-us.catapultsports.com/api/v6',
         'au': 'https://connect-au.catapultsports.com/api/v6'}
HALVES = ('1st Half', '2nd Half')
GK = re.compile(r'goal|keeper|\bgk\b|вратар', re.I)
# optional sensor fields → CSV column (first key found wins)
OPTIONAL = [('Heart Rate', ('hr', 'heart_rate')), ('Player Load', ('pl', 'player_load')),
            ('HDOP', ('hdop', 'HDOP')), ('#Sats', ('sats', 'nsats', 'num_sats', 'satellites', 'sat_count', 'ns'))]
STATS = ['athlete_id', 'athlete_name', 'position_name', 'period_id', 'period_name', 'total_duration', 'field_time',
         'total_distance', 'high_speed_distance', 'velocity_band4_total_distance', 'velocity_band5_total_distance',
         'velocity_band6_total_distance', 'velocity_band7_total_distance', 'velocity_band8_total_distance', 'max_vel']


def env() -> dict:
    out = {}
    p = ROOT / '.env'
    if p.exists():
        for line in p.read_text(encoding='utf-8').splitlines():
            line = line.strip()
            if line and not line.startswith('#') and '=' in line:
                k, v = line.split('=', 1)
                out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def ssl_context() -> ssl.SSLContext:
    """Python from python.org on macOS ships without root certificates: use certifi's (installed with requests)."""
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


class Api:
    def __init__(self, token: str, region: str):
        self.base, self.token, self.ctx = HOSTS[region], token, ssl_context()

    def __call__(self, method: str, path: str, params: dict | None = None, body: dict | None = None):
        url = self.base + path + ('?' + urllib.parse.urlencode(params) if params else '')
        data = json.dumps(body).encode() if body is not None else None
        last = 'retries'
        for attempt in range(5):
            req = urllib.request.Request(url, data=data, method=method, headers={
                'Authorization': f'Bearer {self.token}', 'Accept': 'application/json', 'Content-Type': 'application/json'})
            try:
                with urllib.request.urlopen(req, timeout=180, context=self.ctx) as r:
                    raw = r.read()
                    return json.loads(raw) if raw else None
            except urllib.error.HTTPError as e:
                if e.code == 429 or e.code >= 500:
                    time.sleep(2 ** attempt)
                    continue
                detail = e.read()[:300].decode('utf-8', 'replace').replace(self.token, '<token>')
                sys.exit(f'{method} {path} → HTTP {e.code}: {detail}')
            except urllib.error.URLError as e:
                if isinstance(e.reason, ssl.SSLError):
                    sys.exit(f'{method} {path}: {e.reason}. Run it from the project venv (it has certifi): '
                             f'.venv/bin/python scripts/openfield_sensor_export.py …')
                time.sleep(2 ** attempt)
                last = e
        sys.exit(f'{method} {path} failed ({last})')


def seconds(x: float) -> str:
    s = f'{x:.2f}'.rstrip('0')
    return s + '0' if s.endswith('.') else s


def pick_activity(api: Api, day: str, name: str, start_hms: str | None):
    d = datetime.fromisoformat(day).replace(tzinfo=timezone.utc)
    acts = api('GET', '/activities', {'startTime': int((d - timedelta(days=1)).timestamp()),
                                      'endTime': int((d + timedelta(days=2)).timestamp())}) or []
    hits = [a for a in acts if name.lower() in (a.get('name') or '').lower()]
    if not hits and start_hms:          # the start time may be local or UTC: compare the clock in any whole-hour offset
        want = datetime.strptime(start_hms, '%H:%M:%S').time()
        for a in acts:
            t = datetime.fromtimestamp(a['start_time'], timezone.utc)
            if any((t + timedelta(hours=h)).time() == want for h in range(-12, 15)):
                hits.append(a)
    print('Activities found around that date:')
    for a in acts:
        print(f"  {datetime.fromtimestamp(a['start_time'], timezone.utc):%Y-%m-%d %H:%M:%S} UTC  {a.get('name')}")
    if len(hits) != 1:
        sys.exit(f'Expected one activity matching {name!r}, found {len(hits)}. Use --name with a more exact part of the name.')
    return hits[0]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--date', required=True)
    ap.add_argument('--name', required=True, help='part of the activity name')
    ap.add_argument('--start', default='20:40:44', help='start time hh:mm:ss, used if the name does not match')
    ap.add_argument('--athlete', help='part of the player name, to skip the automatic choice')
    args = ap.parse_args()

    e = env()
    if not e.get('OPENFIELD_API_TOKEN'):
        sys.exit('OPENFIELD_API_TOKEN is not set in .env')
    api = Api(e['OPENFIELD_API_TOKEN'], (e.get('OPENFIELD_REGION') or 'eu').lower())

    act = pick_activity(api, args.date, args.name, args.start)
    aid = act['id']
    detail = api('GET', f'/activities/{aid}') or {}
    if isinstance(detail, list):
        detail = detail[0] if detail else {}
    periods = api('GET', f'/activities/{aid}/periods') or []
    athletes = api('GET', f'/activities/{aid}/athletes') or []
    stats = api('POST', '/stats', body={'parameters': STATS, 'group_by': ['athlete', 'period'],
                                        'filters': [{'name': 'activity_id', 'comparison': '=', 'values': [aid]}]}) or []
    print(f"\nActivity: {act.get('name')} · athletes {len(athletes)} · periods {[p.get('name') for p in periods]}")

    per = {p['name']: p for p in periods if p.get('name') in HALVES}
    if len(per) != 2:
        sys.exit(f'Could not find both halves among periods {[p.get("name") for p in periods]}')
    half_len = {n: (p['end_time'] + p.get('end_centiseconds', 0) / 100) - (p['start_time'] + p.get('start_centiseconds', 0) / 100)
                for n, p in per.items()}

    rows: dict[str, dict] = {}
    for s in stats:
        r = rows.setdefault(s.get('athlete_id'), {'name': s.get('athlete_name'), 'position': s.get('position_name') or '', 'halves': {}})
        if s.get('period_name') in HALVES:
            r['halves'][s['period_name']] = s
    pos = {a.get('athlete_id') or a.get('id'): (a.get('position_name') or a.get('position') or '') for a in athletes}

    def full(r):
        return all(h in r['halves'] and (r['halves'][h].get('total_duration') or 0) >= half_len[h] * 0.98 for h in HALVES)

    def keeper(aid_, r):
        return bool(GK.search(r['position'] or pos.get(aid_, '') or ''))

    print('\nPlayers (position · 1st Half min · 2nd Half min · distance):')
    for k, r in rows.items():
        mins = [round((r['halves'].get(h, {}).get('total_duration') or 0) / 60, 1) for h in HALVES]
        dist = sum(r['halves'].get(h, {}).get('total_distance') or 0 for h in HALVES)
        print(f"  {r['name']:<28} {r['position'] or pos.get(k, '') or '-':<18} {mins[0]:>5} {mins[1]:>5} {dist:>8.0f}"
              f"{'  full' if full(r) else ''}{'  GK' if keeper(k, r) else ''}")

    if args.athlete:
        cands = [(k, r) for k, r in rows.items() if args.athlete.lower() in (r['name'] or '').lower()]
    else:
        cands = [(k, r) for k, r in rows.items() if full(r) and not keeper(k, r)]
        cands.sort(key=lambda kr: -sum(kr[1]['halves'][h].get('total_distance') or 0 for h in HALVES))
    if not cands:
        sys.exit('No outfield player played both halves in full. Use --athlete to choose one.')
    ath_id, ath = cands[0]
    print(f"\nChosen: {ath['name']}")

    sensor = api('GET', f'/activities/{aid}/athletes/{ath_id}/sensor', {'stream_type': 'gps'}) or []
    block = sensor[0] if isinstance(sensor, list) and sensor else sensor
    data = block.get('data') or []
    if not data:
        sys.exit('The sensor endpoint returned no data for this player.')
    keys = sorted({k for d in data[:2000] for k in d})

    def present(cands_):
        for k in cands_:
            vals = [d.get(k) for d in data if d.get(k) is not None]
            if vals and any(v != 0 for v in vals):
                return k
        return None

    extra = [(col, present(ks)) for col, ks in OPTIONAL]
    extra = [(c, k) for c, k in extra if k]
    t = [d['ts'] + (d.get('cs') or 0) / 100 for d in data]
    order = sorted(range(len(data)), key=lambda i: t[i])
    t0 = t[order[0]]

    safe = re.sub(r'[^\w-]+', '_', ath['name'] or 'player').strip('_')
    out = ROOT / 'Claude outputs' / 'openfield-sensor'
    out.mkdir(parents=True, exist_ok=True)
    csv_path = out / f'{args.date}_{safe}_10hz.csv'
    with csv_path.open('w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['Timestamp', 'Velocity', 'Latitude', 'Longitude'] + [c for c, _ in extra])
        for i in order:
            d = data[i]
            w.writerow([seconds(t[i] - t0),
                        d.get('v'), d.get('lat'), d.get('long')] + [d.get(k) for _, k in extra])

    gaps = []
    for a, b in zip(order, order[1:]):
        dt_ = t[b] - t[a]
        if dt_ > 0.1 + 1e-6:
            gaps.append({'from_s': round(t[a] - t0, 2), 'to_s': round(t[b] - t0, 2), 'gap_s': round(dt_, 2),
                         'missing_rows': round(dt_ / 0.1) - 1})
    dupes = sum(1 for a, b in zip(order, order[1:]) if t[b] - t[a] < 0.05)
    zero_pos = sum(1 for d in data if not d.get('lat') and not d.get('long'))

    venue = {k: v for k, v in detail.items() if 'venue' in k.lower() or k.lower() in ('lat', 'lng', 'long', 'latitude', 'longitude')}
    vid = detail.get('venue_id') or (detail['venue'].get('id') if isinstance(detail.get('venue'), dict) else None)
    if vid:
        venue['venue_detail'] = api('GET', f'/venues/{vid}')
    halves = {}
    for n in HALVES:
        p = per[n]
        s = ath['halves'].get(n, {})
        halves[n] = {'start_s': round(p['start_time'] + p.get('start_centiseconds', 0) / 100 - t0, 2),
                     'end_s': round(p['end_time'] + p.get('end_centiseconds', 0) / 100 - t0, 2),
                     **{k: s.get(k) for k in STATS[5:]}}
    summary = {'activity': {'id': aid, 'name': act.get('name'),
                            'start_utc': datetime.fromtimestamp(act['start_time'], timezone.utc).isoformat()},
               'player': ath['name'], 'position': ath['position'] or pos.get(ath_id, ''), 'csv': csv_path.name,
               'rows': len(data), 'first_row_utc': datetime.fromtimestamp(t0, timezone.utc).isoformat(),
               'duration_s': round(t[order[-1]] - t0, 2), 'sensor_fields': keys, 'columns': [c for c, _ in extra],
               'max_v': max((d.get('v') or 0) for d in data), 'rows_without_position': zero_pos,
               'gaps': gaps, 'duplicate_or_close_rows': dupes, 'periods': halves,
               'all_periods': [{'name': p.get('name'), 'start_s': round(p['start_time'] + p.get('start_centiseconds', 0) / 100 - t0, 2),
                                'end_s': round(p['end_time'] + p.get('end_centiseconds', 0) / 100 - t0, 2)} for p in periods],
               'venue': venue, 'activity_fields': sorted(detail)}
    (out / f'{args.date}_{safe}_summary.json').write_text(json.dumps(summary, indent=2, ensure_ascii=False, default=str), encoding='utf-8')
    print(f'\nSaved {len(data)} rows → {csv_path}\nGaps > 0.1 s: {len(gaps)}. Summary saved next to it.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
