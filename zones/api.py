"""
Pitch zones.

  GET/POST          /clubs/{id}/venues/            venues (three pitch corners); write: S&C, analysts, club admin
  PUT/DELETE        /clubs/{id}/venues/{pk}/
  GET               /clubs/{id}/sessions/{sid}/zones/          the match in zones (404 = not counted yet)
  POST              /clubs/{id}/sessions/{sid}/zones/          {venue: id|'detect', attack: auto|br|bl} → count now (reads 10 Hz from OpenField)
  GET               /clubs/{id}/players/{pid}/zones/?from=&to= the player's zones over a period
  GET               /clubs/{id}/zones/export.xlsx?from=&to=    one row per player per match, like the template's Log
"""
from datetime import date

from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework import generics, serializers, status
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response

from api.permissions import ClubScopedMixin, HasClubCapability
from clubs.models import Player
from clubs.permissions import Cap
from football.models import TrainingSession

from . import services as svc
from .models import MatchZones, PlayerZones, Venue


class VenueSerializer(serializers.ModelSerializer):
    geometry = serializers.SerializerMethodField()

    class Meta:
        model = Venue
        fields = ('id', 'name', 'is_home', 'bl_lat', 'bl_lon', 'br_lat', 'br_lon', 'tl_lat', 'tl_lon', 'geometry')

    def get_geometry(self, v):
        g = v.geometry()
        return {'length': round(g['length'], 1), 'width': round(g['width'], 1), 'angle': round(g['angle'], 1), 'issues': v.issues()}

    def validate(self, attrs):
        for k in ('bl_lat', 'br_lat', 'tl_lat'):
            if k in attrs and not -90 <= attrs[k] <= 90:
                raise ValidationError({k: _('Latitude is between -90 and 90.')})
        for k in ('bl_lon', 'br_lon', 'tl_lon'):
            if k in attrs and not -180 <= attrs[k] <= 180:
                raise ValidationError({k: _('Longitude is between -180 and 180.')})
        return attrs


class _View(ClubScopedMixin, generics.GenericAPIView):
    permission_classes = (HasClubCapability,)
    required_cap = Cap.VIEW_PHYSICAL_LOAD
    write_cap = Cap.MANAGE_METRICS


class VenuesView(_View):
    def get(self, request, club_id=None):
        return Response(VenueSerializer(Venue.objects.filter(club=self.club), many=True).data)

    def post(self, request, club_id=None):
        s = VenueSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        v = s.save(club=self.club)
        if v.is_home:
            Venue.objects.filter(club=self.club).exclude(pk=v.pk).update(is_home=False)
        return Response(VenueSerializer(v).data, status=status.HTTP_201_CREATED)


class VenueView(_View):
    def put(self, request, club_id=None, pk=None):
        v = get_object_or_404(Venue, club=self.club, pk=pk)
        s = VenueSerializer(v, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        v = s.save()
        if v.is_home:
            Venue.objects.filter(club=self.club).exclude(pk=v.pk).update(is_home=False)
        return Response(VenueSerializer(v).data)

    def delete(self, request, club_id=None, pk=None):
        v = get_object_or_404(Venue, club=self.club, pk=pk)
        if v.matches.exists():
            raise ValidationError(_('Matches are counted on this venue: change their venue first.'))
        v.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class SessionZonesView(_View):
    write_cap = Cap.VIEW_PHYSICAL_LOAD                     # counting changes nothing the staff wrote

    def session(self, sid):
        return get_object_or_404(TrainingSession, club=self.club, pk=sid)

    def get(self, request, club_id=None, sid=None):
        s = self.session(sid)
        mz = MatchZones.objects.filter(training_session=s).select_related('venue').first()
        if mz is None:
            raise NotFound(_('Not counted yet.'))
        return Response(svc.result(mz))

    def post(self, request, club_id=None, sid=None):
        s = self.session(sid)
        venue, streams = None, None
        try:
            if request.data.get('venue') == 'detect':
                venue, streams = svc.detect_venue(s)          # a draft pitch from where the players ran
            elif request.data.get('venue'):
                venue = get_object_or_404(Venue, club=self.club, pk=request.data['venue'])
            mz = svc.compute_session(s, venue=venue, attack=request.data.get('attack'), streams=streams)
        except svc.ZonesError as e:
            raise ValidationError(str(e))
        return Response(svc.result(mz))


def _period(q):
    today = timezone.localdate()
    try:
        return (date.fromisoformat(q['from']) if q.get('from') else date(today.year, 1, 1),
                date.fromisoformat(q['to']) if q.get('to') else today)
    except ValueError:
        raise ValidationError({'date': _('Use YYYY-MM-DD.')})


class PlayerZonesView(_View):
    def get(self, request, club_id=None, pk=None):
        return Response(svc.season(get_object_or_404(Player, club=self.club, pk=pk), *_period(request.query_params)))


class ExportView(_View):
    def get(self, request, club_id=None):
        from openpyxl import Workbook

        from reports import kit
        start, end = _period(request.query_params)
        rows = (PlayerZones.objects.filter(club=self.club, parent__training_session__start__date__gte=start,
                                           parent__training_session__start__date__lte=end)
                .select_related('player', 'parent__training_session').order_by('parent__training_session__start', 'player__shirt_number'))
        head = ['Date', 'Match', 'Player', 'Total (m)', 'HSR (m)', 'Sprint (m)', 'Own half HSR', 'Opp. half HSR', 'Def. third HSR',
                'Mid third HSR', 'Att. third HSR', 'Left HSR', 'Central HSR', 'Right HSR', 'No GPS (s)']
        out = []
        for r in rows:
            s, d, h = r.parent.training_session, r.values.get('dist', {}), r.values.get('hsr', {})
            out.append([timezone.localtime(s.start).date(), s.name, r.player.display_name, round(d.get('total', 0)), round(h.get('total', 0)),
                        round(r.values.get('spr', {}).get('total', 0))] + [round(h.get(k, 0)) for k in
                        ('own', 'opp', 'def', 'mid', 'att', 'left', 'central', 'right')] + [round(r.no_gps_rows / 10)])
        wb = Workbook()
        ws = kit.sheet(wb, 'Pitch zones', head, out, first=True, wide_col=2)
        for row in ws.iter_rows(min_row=2):
            row[0].number_format = 'DD.MM.YYYY'
        resp = HttpResponse(kit.xlsx_bytes(wb), content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        resp['Content-Disposition'] = f'attachment; filename="pitch-zones-{start}-{end}.xlsx"'
        return resp
