"""
Whoop and Oura API clients: OAuth (authorization URL, code exchange, refresh) and the nightly numbers.

The Whoop part is ported from Aurora (github.com/mersaidz/aurora-backend, workouts/whoop.py): the endpoints,
the Z-suffixed timestamps, the next_token/nextToken pagination quirk with its loop guard, naps skipped, and
sleep = light + REM + deep. Changed for FDC: one row per player per night, refresh tokens through the
`offline` scope, no workouts (OpenField already records the sessions).

Oura (API v2): OAuth only (personal tokens were retired in Dec 2025); data needs an active Oura Membership
on Gen3 and later rings; up to 10 users until Oura approves the app.
"""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone as dt_tz
from decimal import Decimal
from urllib.parse import urlencode

import requests
from django.conf import settings
from django.utils import timezone

logger = logging.getLogger(__name__)
TIMEOUT = 20


class WearableError(Exception):
    """Something the staff or the player can act on (reconnect, membership, settings)."""


def _post(url, data):
    return requests.post(url, data=data, timeout=TIMEOUT)


def _get(url, token, params):
    return requests.get(url, headers={'Authorization': f'Bearer {token}'}, params=params, timeout=TIMEOUT)


def _dec(v, places='0.1'):
    return None if v is None else Decimal(str(v)).quantize(Decimal(places))


class Client:
    name = ''
    auth_url = token_url = ''
    scopes = ''

    def cfg(self, key):
        return getattr(settings, f'{self.name.upper()}_{key}', '')

    @property
    def configured(self) -> bool:
        return bool(self.cfg('CLIENT_ID') and self.cfg('CLIENT_SECRET') and self.cfg('REDIRECT_URI'))

    def authorization_url(self, state: str) -> str:
        return f'{self.auth_url}?' + urlencode({'client_id': self.cfg('CLIENT_ID'), 'redirect_uri': self.cfg('REDIRECT_URI'),
                                                 'response_type': 'code', 'scope': self.scopes, 'state': state})

    def _token(self, payload) -> dict:
        r = _post(self.token_url, {**payload, 'client_id': self.cfg('CLIENT_ID'), 'client_secret': self.cfg('CLIENT_SECRET')})
        if not r.ok:
            logger.warning('%s token request failed: HTTP %s', self.name, r.status_code)   # the body may echo secrets
            raise WearableError(f'{self.name}: token request failed (HTTP {r.status_code})')
        return r.json()

    def exchange(self, code: str) -> dict:
        return self._token({'grant_type': 'authorization_code', 'code': code, 'redirect_uri': self.cfg('REDIRECT_URI')})

    def store_tokens(self, conn, data: dict) -> None:
        conn.access_token = data['access_token']
        if data.get('refresh_token'):
            conn.refresh_token = data['refresh_token']
        conn.token_expires = timezone.now() + timedelta(seconds=int(data.get('expires_in') or 3600))
        if data.get('scope'):
            conn.scopes = data['scope'].split(' ')

    def ensure_token(self, conn) -> None:
        if conn.token_valid:
            return
        if not conn.refresh_token:
            raise WearableError('reconnect')
        self.store_tokens(conn, self._token({'grant_type': 'refresh_token', 'refresh_token': conn.refresh_token, **self.refresh_extra()}))
        conn.save(update_fields=['access_token', 'refresh_token', 'token_expires', 'scopes', 'updated_at'])

    def refresh_extra(self) -> dict:
        return {}

    def get(self, conn, path, params) -> dict:
        r = _get(self.api + path, conn.access_token, params)
        if r.status_code == 401:
            raise WearableError('reconnect')
        if r.status_code == 403:
            raise WearableError('forbidden')
        r.raise_for_status()
        return r.json()

    def daily(self, conn, start: date, end: date) -> dict[date, dict]:
        raise NotImplementedError


class Whoop(Client):
    name = 'whoop'
    auth_url = 'https://api.prod.whoop.com/oauth/oauth2/auth'
    token_url = 'https://api.prod.whoop.com/oauth/oauth2/token'
    api = 'https://api.prod.whoop.com/developer/'
    scopes = 'offline read:recovery read:sleep read:cycles'

    def refresh_extra(self):
        return {'scope': 'offline'}

    def _pages(self, conn, path, start, end, max_pages=200):
        params = {'start': start.isoformat().replace('+00:00', 'Z'), 'end': end.isoformat().replace('+00:00', 'Z'), 'limit': 25}
        seen = set()
        for _ in range(max_pages):
            page = self.get(conn, path, params)
            yield from page.get('records', [])
            nxt = page.get('next_token')          # Whoop: next_token in the response, nextToken in the query
            if not nxt:
                return
            if nxt in seen:
                raise WearableError('whoop pagination loop')
            seen.add(nxt)
            params['nextToken'] = nxt
        raise WearableError('whoop pagination too long')

    def daily(self, conn, start, end):
        lo = datetime.combine(start, datetime.min.time(), tzinfo=dt_tz.utc)
        hi = datetime.combine(end + timedelta(days=1), datetime.min.time(), tzinfo=dt_tz.utc)
        days: dict[date, dict] = {}
        for rec in self._pages(conn, 'v2/recovery', lo, hi):
            s = rec.get('score') or {}
            if rec.get('score_state') != 'SCORED':
                continue
            d = datetime.fromisoformat(rec['created_at'].replace('Z', '+00:00')).date()
            days.setdefault(d, {}).update({
                'recovery_score': s.get('recovery_score'), 'rhr': s.get('resting_heart_rate'),
                'hrv_ms': _dec(s.get('hrv_rmssd_milli')), 'spo2': _dec(s.get('spo2_percentage')),
                'skin_temp_delta': _dec(s.get('skin_temp_celsius'), '0.01')})
        for rec in self._pages(conn, 'v2/activity/sleep', lo, hi):
            if rec.get('nap') or rec.get('score_state') != 'SCORED':
                continue                          # a nap is not "the night"
            s = rec.get('score') or {}
            st = s.get('stage_summary') or {}
            asleep = sum(st.get(k) or 0 for k in ('total_light_sleep_time_milli', 'total_rem_sleep_time_milli', 'total_slow_wave_sleep_time_milli'))
            d = datetime.fromisoformat(rec['end'].replace('Z', '+00:00')).date()
            days.setdefault(d, {}).update({
                'sleep_minutes': round(asleep / 60000) if asleep else None,
                'sleep_score': s.get('sleep_performance_percentage'), 'respiratory_rate': _dec(s.get('respiratory_rate'))})
        return {d: {k: v for k, v in row.items() if v is not None} for d, row in days.items() if start <= d <= end}


class Oura(Client):
    name = 'oura'
    auth_url = 'https://cloud.ouraring.com/oauth/authorize'
    token_url = 'https://api.ouraring.com/oauth/token'
    api = 'https://api.ouraring.com/v2/usercollection/'
    scopes = 'daily heartrate personal'

    def _pages(self, conn, path, start, end, max_pages=100):
        params = {'start_date': start.isoformat(), 'end_date': end.isoformat()}
        for _ in range(max_pages):
            page = self.get(conn, path, params)
            yield from page.get('data', [])
            if not page.get('next_token'):
                return
            params['next_token'] = page['next_token']
        raise WearableError('oura pagination too long')

    def daily(self, conn, start, end):
        days: dict[date, dict] = {}
        for rec in self._pages(conn, 'sleep', start, end + timedelta(days=1)):
            if rec.get('type') != 'long_sleep':   # naps and rests are not "the night"
                continue
            d = date.fromisoformat(rec['day'])
            secs = rec.get('total_sleep_duration')
            days.setdefault(d, {}).update({
                'hrv_ms': _dec(rec.get('average_hrv')), 'rhr': rec.get('lowest_heart_rate'),
                'sleep_minutes': round(secs / 60) if secs else None, 'respiratory_rate': _dec(rec.get('average_breath'))})
        for rec in self._pages(conn, 'daily_readiness', start, end):
            days.setdefault(date.fromisoformat(rec['day']), {}).update({
                'recovery_score': rec.get('score'), 'skin_temp_delta': _dec(rec.get('temperature_deviation'), '0.01')})
        for rec in self._pages(conn, 'daily_sleep', start, end):
            days.setdefault(date.fromisoformat(rec['day']), {})['sleep_score'] = rec.get('score')
        return {d: {k: v for k, v in row.items() if v is not None} for d, row in days.items() if start <= d <= end}


CLIENTS = {'whoop': Whoop(), 'oura': Oura()}
