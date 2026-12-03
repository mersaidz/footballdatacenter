"""
Read views that power the web app: squad status, session history and detail,
microcycle, a player's load history. Values for the chosen metric set come from
the same definitions as /loads/, so every screen agrees.
"""
from datetime import date

from django.shortcuts import get_object_or_404
from django.utils.translation import gettext as _
from rest_framework import generics, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response

from clubs.models import Player
from clubs.permissions import Cap
from football.models import ActivityPeriod, PeriodLoad, PlayerLoad, TrainingSession
from metrics.labels import metric_dict
from football.services import performance as perf
from metrics.models import MetricDefinition
from metrics.services import CORE_METRICS, ensure_core_metrics, value_of

from wellness.services import rpe_for_session

from .permissions import ClubScopedMixin, HasClubCapability
from .views import resolve_metric_set


def _date(value):
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ValidationError({'date': _('Use YYYY-MM-DD.')})


def _team(view):
    team = perf.own_team(view.club)
    if team is None:
        raise NotFound(_('The club has no own team yet: run a sync first.'))
    return team


class _LoadView(ClubScopedMixin, generics.GenericAPIView):
    permission_classes = (HasClubCapability,)
    required_cap = Cap.VIEW_PHYSICAL_LOAD


class SquadStatusView(_LoadView):
    """GET /clubs/{id}/squad-status/?date=YYYY-MM-DD — readiness traffic light (default: day after the last session)."""

    def get(self, request, club_id=None):
        data = perf.squad_status(_team(self), _date(request.query_params.get('date')))
        if not self.has_cap(Cap.VIEW_WELLNESS_DETAILS):          # coaches: how he feels overall, not what he said
            for row in data['players']:
                if row.get('wellness'):
                    row['wellness'] = {k: row['wellness'][k] for k in ('level', 'total', 'z', 'normal')}
                for r in row['reasons']:
                    r.pop('flags', None)
        return Response(data)


class MicrocycleView(_LoadView):
    """GET /clubs/{id}/microcycle/?match=<session id> — the week into a match (default: the latest)."""

    def get(self, request, club_id=None):
        team = _team(self)
        match = None
        if mid := request.query_params.get('match'):
            match = get_object_or_404(TrainingSession, club=self.club, team=team, pk=mid, session_type='match')
        return Response(perf.microcycle(team, match))


def metric_columns(club, user, params):
    ensure_core_metrics(club)
    ms = resolve_metric_set(club, user, None if params.get('metric_set') in (None, '', 'default') else params.get('metric_set'))
    keys = ms.metric_keys if ms else [m['key'] for m in CORE_METRICS]
    defs = {d.key: d for d in MetricDefinition.objects.filter(club=club, key__in=keys)}
    ordered = [defs[k] for k in keys if k in defs]
    display = params.get('display') or (ms.display if ms else 'absolute')
    from reports.columns import keepers_only
    meta = {'id': ms.pk if ms else None, 'name': ms.name if ms else 'Core', 'display': display,
            'metrics': [metric_dict(d, aggregation=d.aggregation) for d in ordered], 'keepers_only': keepers_only(ordered)}
    return ordered, display, meta


class SessionViewSet(ClubScopedMixin, viewsets.ViewSet):
    """
    GET /clubs/{id}/sessions/?from=&to=&type=match|training   history, newest first
    GET /clubs/{id}/sessions/{sid}/?metric_set=&display=        one session: periods and every player's values
    """
    permission_classes = (HasClubCapability,)
    required_cap = Cap.VIEW_PHYSICAL_LOAD

    def list(self, request, club_id=None):
        from zones.models import MatchZones
        p = request.query_params
        rows = perf.session_summaries(_team(self), _date(p.get('from')), _date(p.get('to')), p.get('type'))
        zones = {mz.training_session_id: (mz.direction_checked or mz.direction_source == 'manual') and not mz.venue.issues()
                 for mz in MatchZones.objects.filter(training_session_id__in=[r['id'] for r in rows]).select_related('venue')}
        for r in rows:                                    # pitch zones: counted, and whether direction or pitch need a look
            r['zones'] = None if r['id'] not in zones else ('ok' if zones[r['id']] else 'check')
        return Response(rows)

    def retrieve(self, request, club_id=None, pk=None):
        session = get_object_or_404(TrainingSession, club=self.club, pk=pk)
        defs, display, meta = metric_columns(self.club, request.user, request.query_params)
        periods = list(ActivityPeriod.objects.filter(training_session=session).order_by('start'))
        by_player_period = {}
        for pl in PeriodLoad.objects.filter(period__in=periods).select_related('period'):
            by_player_period.setdefault(pl.player_id, {})[pl.period_id] = {d.key: value_of(pl, d, display) for d in defs}
        rpe = rpe_for_session(session)
        rows = []
        loads = PlayerLoad.objects.filter(training_session=session).select_related('player').order_by('-duration_min')
        if meta['keepers_only']:                          # a keepers' set: the 2-3 keepers, not the whole squad
            gk = perf.goalkeepers(session.team)
            if loads.filter(player_id__in=gk).exists():
                loads = loads.filter(player_id__in=gk)
            else:
                meta['keepers_only'] = False              # positions not set yet: better everyone than an empty table
        for load in loads:
            p = load.player
            rows.append({
                'player_id': p.pk, 'name': p.display_name, 'shirt_number': p.shirt_number, 'position': p.primary_position,
                'participation': load.participation, 'flagged': bool(load.quality_flags), 'load_basis': load.load_basis,
                'values': {d.key: value_of(load, d, display) for d in defs},
                'periods': by_player_period.get(p.pk, {}),
                'rpe': rpe.get(p.pk, {}).get('rpe'), 'srpe': rpe.get(p.pk, {}).get('srpe'),
            })
        neighbours = TrainingSession.objects.filter(club=self.club, team=session.team)
        prev = neighbours.filter(start__lt=session.start).order_by('-start').first()
        nxt = neighbours.filter(start__gt=session.start).order_by('start').first()
        return Response({
            'session': {'id': session.pk, 'date': session.start.date().isoformat(), 'start': session.start.isoformat(),
                        'end': session.end.isoformat() if session.end else None, 'name': session.name,
                        'md': session.md_code, 'type': session.session_type,
                        'previous_id': prev.pk if prev else None, 'next_id': nxt.pk if nxt else None},
            'metric_set': meta,
            'periods': [{'id': pr.id, 'name': pr.name, 'role': pr.role, 'role_label': str(pr.get_role_display()),
                         'minutes': round(pr.duration_min, 1) if pr.duration_min is not None else None,
                         'counts_as_play': pr.role in ActivityPeriod.PLAYING_ROLES} for pr in periods],
            'rows': rows,
            'rpe': {'answered': sum(1 for r in rows if r['rpe'] is not None), 'squad': len(rows),
                    'mean': round(sum(r['rpe'] for r in rows if r['rpe'] is not None) / max(1, sum(1 for r in rows if r['rpe'] is not None)), 1)
                    if any(r['rpe'] is not None for r in rows) else None},
        })


class PlayerHistoryView(_LoadView):
    """GET /clubs/{id}/players/{pid}/load-history/?to=YYYY-MM-DD — daily load, ACWR, MD profile, match log."""

    def get(self, request, club_id=None, pk=None):
        player = get_object_or_404(Player, club=self.club, pk=pk)
        return Response({'player': {'id': player.pk, 'name': player.display_name, 'shirt_number': player.shirt_number,
                                    'position': player.primary_position, 'foot': player.preferred_foot},
                         **perf.player_history(player, _date(request.query_params.get('to')))})


class DailyReportView(_LoadView):
    """GET /clubs/{id}/reports/daily.pdf|xlsx?date=YYYY-MM-DD&lang=ru — the squad status as a document."""

    def get(self, request, club_id=None, fmt='pdf'):
        from django.http import HttpResponse
        from django.utils.translation import get_language
        from reports import daily

        if fmt not in ('pdf', 'xlsx'):
            raise NotFound()
        team = _team(self)
        lang = request.query_params.get('lang') or (get_language() or 'ru')[:2]
        data = daily.build(team, _date(request.query_params.get('date')), lang)
        name = f"status-{data['as_of'].isoformat()}"
        if fmt == 'xlsx':
            body, ctype = daily.xlsx(data), 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        else:
            body, ctype = daily.pdf(data), 'application/pdf'
        resp = HttpResponse(body, content_type=ctype)
        resp['Content-Disposition'] = f'attachment; filename="{name}.{fmt}"'
        return resp


def _file(body: bytes, fmt: str, name: str):
    from django.http import HttpResponse
    resp = HttpResponse(body, content_type='application/pdf' if fmt == 'pdf' else
                        'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    resp['Content-Disposition'] = f'attachment; filename="{name}.{fmt}"'
    return resp


def _lang(request) -> str:
    from django.utils.translation import get_language
    return request.query_params.get('lang') or (get_language() or 'ru')[:2]


class SessionReportView(_LoadView):
    """GET /clubs/{id}/reports/session/{session_id}.pdf|xlsx — a training session: players vs match and usual MD, drills."""

    def get(self, request, club_id=None, pk=None, fmt='pdf'):
        from reports import session as report

        if fmt not in ('pdf', 'xlsx'):
            raise NotFound()
        s = get_object_or_404(TrainingSession, club=self.club, pk=pk)
        if s.session_type == 'match':
            raise NotFound()
        from django.utils import translation
        lang = _lang(request)
        with translation.override(lang):
            metrics, _d, _m = metric_columns(self.club, request.user, request.query_params)
            data = report.build(s.team, s, lang, metrics)
        return _file(report.pdf(data) if fmt == 'pdf' else report.xlsx(data), fmt, f'session-{s.start.date().isoformat()}')


class WeeklyReportView(_LoadView):
    """GET /clubs/{id}/reports/week.pdf|xlsx?date=YYYY-MM-DD — Monday to Sunday of the week holding `date`."""

    def get(self, request, club_id=None, fmt='pdf'):
        from reports import weekly

        if fmt not in ('pdf', 'xlsx'):
            raise NotFound()
        from django.utils import translation
        lang = _lang(request)
        with translation.override(lang):
            metrics, _d, _m = metric_columns(self.club, request.user, request.query_params)
            data = weekly.build(_team(self), _date(request.query_params.get('date')), lang, metrics)
        return _file(weekly.pdf(data) if fmt == 'pdf' else weekly.xlsx(data), fmt, f"week-{data['start'].isoformat()}")


LOGO_MAX_BYTES = 400 * 1024


class ClubLogoView(ClubScopedMixin, generics.GenericAPIView):
    """
    PUT    /clubs/{id}/logo/  {"data": "data:image/png;base64,..."}  club crest for the app and reports
    DELETE /clubs/{id}/logo/
    Club admins, S&C and analysts (MANAGE_METRICS) may change it.
    """
    permission_classes = (HasClubCapability,)
    required_cap = Cap.VIEW_FOOTBALL_DATA
    write_cap = Cap.MANAGE_METRICS

    def put(self, request, club_id=None):
        import base64
        import binascii
        import io
        from PIL import Image

        data = str(request.data.get('data') or '')
        head, _sep, b64 = data.partition(',')
        if head not in ('data:image/png;base64', 'data:image/jpeg;base64'):
            raise ValidationError({'data': _('Upload a PNG or JPEG image.')})
        try:
            raw = base64.b64decode(b64, validate=True)
        except (binascii.Error, ValueError):
            raise ValidationError({'data': _('Upload a PNG or JPEG image.')})
        if len(raw) > LOGO_MAX_BYTES:
            raise ValidationError({'data': _('The image is too large (400 KB at most).')})
        try:
            with Image.open(io.BytesIO(raw)) as im:
                im.verify()
                if im.format not in ('PNG', 'JPEG'):
                    raise ValueError
        except Exception:
            raise ValidationError({'data': _('Upload a PNG or JPEG image.')})
        self.club.logo = data
        self.club.save(update_fields=['logo', 'updated_at'])
        return Response({'ok': True})

    def delete(self, request, club_id=None):
        self.club.logo = ''
        self.club.save(update_fields=['logo', 'updated_at'])
        return Response({'ok': True})


class MatchReportView(_LoadView):
    """GET /clubs/{id}/reports/match/{session_id}.pdf|xlsx?lang=ru — GPS now, football part once events arrive."""

    def get(self, request, club_id=None, pk=None, fmt='pdf'):
        from django.http import HttpResponse
        from django.utils.translation import get_language
        from reports import match

        if fmt not in ('pdf', 'xlsx'):
            raise NotFound()
        session = get_object_or_404(TrainingSession, club=self.club, pk=pk, session_type='match')
        lang = request.query_params.get('lang') or (get_language() or 'ru')[:2]
        fm = None
        if fid := request.query_params.get('football_match'):          # demo / manual: which provider match is this
            from football.models import Match
            fm = get_object_or_404(Match, club=self.club, pk=fid)
        data = match.build(session.team, session, lang, fm)
        body = match.pdf(data) if fmt == 'pdf' else match.xlsx(data)
        resp = HttpResponse(body, content_type='application/pdf' if fmt == 'pdf' else
                            'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        resp['Content-Disposition'] = f'attachment; filename="match-{session.start.date().isoformat()}.{fmt}"'
        return resp


class SuggestTargetsView(_LoadView):
    """GET /clubs/{id}/load-settings/suggest/?weeks=8 — what the club's own MD-4, MD-3… really gave, as % of a match."""

    def get(self, request, club_id=None):
        from football.services import day_load
        try:
            weeks = max(2, min(26, int(request.query_params.get('weeks') or 8)))
        except ValueError:
            weeks = 8
        return Response(day_load.suggest_targets(_team(self), weeks, _date(request.query_params.get('to'))))


class LoadSettingsView(ClubScopedMixin, generics.GenericAPIView):
    """
    GET /clubs/{id}/load-settings/   the club's status thresholds, the defaults and the allowed range
    PUT /clubs/{id}/load-settings/   {"values": {...}}  overrides; a value equal to the default is dropped
    Anyone who sees loads can read them (the "how we count" help uses them); S&C, analysts and
    club admins (MANAGE_METRICS) change them.
    """
    permission_classes = (HasClubCapability,)
    required_cap = Cap.VIEW_PHYSICAL_LOAD
    write_cap = Cap.MANAGE_METRICS

    def _payload(self):
        from football.services import thresholds as T
        th = T.for_club(self.club)
        from football.services import day_load
        stored = self.club.load_settings or {}
        return {'values': T.as_dict(th), 'defaults': T.as_dict(T.DEFAULT),
                'limits': {k: {'min': lo, 'max': hi, 'step': st} for k, (lo, hi, st) in T.LIMITS.items()},
                'changed': sorted(k for k in stored if k != 'md_targets') + (['md_targets'] if stored.get('md_targets') else []),
                'md_targets': day_load.md_targets(self.club), 'md_targets_default': day_load.DEFAULT_MD_TARGETS,
                'md_tolerance': th.corridor, 'min_history': day_load.MIN_HISTORY}

    def get(self, request, club_id=None):
        return Response(self._payload())

    def put(self, request, club_id=None):
        from football.services import thresholds as T
        msgs = {
            'number': _('Enter a number.'),
            'range': _('Outside the allowed range.'),
            'below_reduce': _('“Hold” must be below “Reduce”.'),
            'below_hold': _('“Build up” must be below “Hold”.'),
            'below_green': _('“Red” must be below “Green”.'),
        }
        try:
            cleaned = T.clean(request.data.get('values') or {})
        except T.ThresholdError as e:
            raise ValidationError({e.field: msgs.get(e.code, e.code)})
        targets = (self.club.load_settings or {}).get('md_targets') or {}
        if 'md_targets' in request.data:
            import re
            from football.services import day_load
            targets = {}
            for k, v in (request.data.get('md_targets') or {}).items():
                key = day_load.md_key(k)
                if not re.fullmatch(r'MD([+-]\d)?', key):
                    raise ValidationError({'md_targets': _('Day codes look like MD-3 or MD+1.')})
                if not isinstance(v, dict):
                    v = {'dist': v}
                row = {}
                for m, x in v.items():
                    if m not in day_load.MEASURES or x in (None, ''):
                        continue
                    try:
                        x = int(x)
                    except (TypeError, ValueError):
                        raise ValidationError({'md_targets': _('Enter a number.')})
                    if not 5 <= x <= 150:
                        raise ValidationError({'md_targets': _('Outside the allowed range.')})
                    if day_load.DEFAULT_MD_TARGETS.get(key, {}).get(m) != x:
                        row[m] = x
                if row:
                    targets[key] = row
        self.club.load_settings = {**cleaned, **({'md_targets': targets} if targets else {})}
        self.club.save(update_fields=['load_settings'])
        return Response(self._payload())


class PlayerHeartView(_LoadView):
    """GET /clubs/{id}/players/{pk}/heart/ — heart cost of each unit of PlayerLoad, against the player's usual."""

    def get(self, request, club_id=None, pk=None):
        from django.shortcuts import get_object_or_404

        from clubs.models import Player
        from football.services import heart
        return Response(heart.ratio_series(get_object_or_404(Player, club=self.club, pk=pk)))
