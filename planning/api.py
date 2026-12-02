"""
Training plan endpoints (club staff).

  GET    /clubs/{id}/plans/?from=YYYY-MM-DD&to=YYYY-MM-DD    plans of the own team, with blocks and a short fact
  POST   /clubs/{id}/plans/                                   new plan (the text is read into blocks)
  GET    /clubs/{id}/plans/{pk}/                              one plan with the full plan-against-fact
  PUT    /clubs/{id}/plans/{pk}/   DELETE /clubs/{id}/plans/{pk}/
  POST   /clubs/{id}/plans/parse/      {text}                 how the platform reads a text (live, while typing)
  POST   /clubs/{id}/plans/copy-week/  {from, to}             copy a week (Mondays); days with a plan are kept
  GET    /clubs/{id}/plans/season/?from=&to=                  the season counted
  GET    /clubs/{id}/plans/library/?from=                     the club's drills with what they really gave
  GET    /clubs/{id}/plans/export.xlsx?from=&to=&lang=        the plan of a period (up to a year) with the fact, for Excel

Everyone on the staff reads; coaches, S&C, analysts and the club admin write (EDIT_PLANS).
"""
from datetime import date, timedelta

from django.db import IntegrityError
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework import generics, serializers, status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from api.permissions import ClubScopedMixin, HasClubCapability
from clubs.models import Team
from clubs.permissions import Cap

from . import parse as P
from . import services as svc
from .models import TrainingPlan


class PlanIn(serializers.ModelSerializer):
    class Meta:
        model = TrainingPlan
        fields = ('date', 'start_time', 'place', 'kind', 'md_code', 'stage', 'load', 'focus', 'tasks', 'text', 'notes',
                  'player_note', 'show_players')
        extra_kwargs = {f: {'required': False} for f in fields if f != 'date'}


def _plan(p: TrainingPlan, with_fact=False) -> dict:
    blocks = list(p.blocks.all())
    out = {'id': p.pk, 'date': p.date.isoformat(), 'start_time': p.start_time.strftime('%H:%M') if p.start_time else None,
           'place': p.place, 'kind': p.kind, 'md_code': p.md_code, 'stage': p.stage, 'load': p.load, 'focus': p.focus,
           'tasks': p.tasks, 'text': p.text, 'notes': p.notes, 'player_note': p.player_note, 'show_players': p.show_players,
           'blocks': [svc.block_dict(b) for b in blocks], 'planned_minutes': svc.planned_minutes(blocks),
           'updated_at': p.updated_at.isoformat() if getattr(p, 'updated_at', None) else None}
    if with_fact:
        out['fact'] = svc.fact(p, blocks)
    else:
        s = p.sessions().first()
        out['session_id'] = s.pk if s else None
    return out


def _d(value, default=None):
    if not value:
        return default
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ValidationError({'date': _('Use YYYY-MM-DD.')})


class _PlanView(ClubScopedMixin, generics.GenericAPIView):
    permission_classes = (HasClubCapability,)
    required_cap = Cap.VIEW_FOOTBALL_DATA
    write_cap = Cap.EDIT_PLANS

    def team(self) -> Team:
        team = Team.objects.filter(club=self.club, is_own=True).order_by('pk').first()
        if team is None:
            raise ValidationError(_('The club has no own team yet: run a sync first.'))
        return team


class PlansView(_PlanView):
    def get(self, request, club_id=None):
        today = timezone.localdate()
        start = _d(request.query_params.get('from'), today - timedelta(today.weekday()))
        end = _d(request.query_params.get('to'), start + timedelta(6))
        if (end - start).days > 400:
            raise ValidationError(_('Ask for at most a year at a time.'))
        plans = TrainingPlan.objects.filter(team=self.team(), date__gte=start, date__lte=end).prefetch_related('blocks')
        return Response({'from': start.isoformat(), 'to': end.isoformat(), 'plans': [_plan(p) for p in plans],
                         'can_edit': self.has_cap(Cap.EDIT_PLANS)})

    def post(self, request, club_id=None):
        s = PlanIn(data=request.data)
        s.is_valid(raise_exception=True)
        try:
            plan = TrainingPlan.objects.create(club=self.club, team=self.team(), created_by=request.user, updated_by=request.user,
                                               **s.validated_data)
        except IntegrityError:
            raise ValidationError(_('There is already a plan for this day and time.'))
        svc.save_blocks(plan)
        return Response(_plan(plan, with_fact=True), status=status.HTTP_201_CREATED)


class PlanView(_PlanView):
    def obj(self, pk):
        return get_object_or_404(TrainingPlan, club=self.club, pk=pk)

    def get(self, request, club_id=None, pk=None):
        return Response(_plan(self.obj(pk), with_fact=True))

    def put(self, request, club_id=None, pk=None):
        plan = self.obj(pk)
        s = PlanIn(plan, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        try:
            plan = s.save(updated_by=request.user)
        except IntegrityError:
            raise ValidationError(_('There is already a plan for this day and time.'))
        svc.save_blocks(plan)
        return Response(_plan(plan, with_fact=True))

    def delete(self, request, club_id=None, pk=None):
        self.obj(pk).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class ParseView(_PlanView):
    write_cap = Cap.VIEW_FOOTBALL_DATA              # reading a text changes nothing

    def post(self, request, club_id=None):
        text = str(request.data.get('text') or '')[:20000]
        blocks = P.parse(text)
        return Response({'blocks': [b.as_dict() for b in blocks], 'minutes': P.total_minutes(blocks)})


class CopyWeekView(_PlanView):
    def post(self, request, club_id=None):
        src, dst = _d(request.data.get('from')), _d(request.data.get('to'))
        if not src or not dst or src.weekday() != 0 or dst.weekday() != 0:
            raise ValidationError(_('Give two Mondays: from and to.'))
        n = svc.copy_week(self.team(), src, dst, request.user)
        return Response({'copied': n})


class SeasonView(_PlanView):
    def get(self, request, club_id=None):
        team = self.team()
        first = TrainingPlan.objects.filter(team=team).order_by('date').values_list('date', flat=True).first()
        today = timezone.localdate()
        start = _d(request.query_params.get('from'), first or today - timedelta(365))
        end = _d(request.query_params.get('to'), max(today, TrainingPlan.objects.filter(team=team).order_by('-date')
                                                       .values_list('date', flat=True).first() or today))
        return Response(svc.season(team, start, end))


class ExportView(_PlanView):
    """GET /clubs/{id}/plans/export.xlsx?from=&to=&fact=1 — the plan of a period with what was measured, for Excel."""

    def get(self, request, club_id=None):
        from django.http import HttpResponse
        from . import export
        team = self.team()
        today = timezone.localdate()
        start = _d(request.query_params.get('from'), date(today.year, 1, 1))
        end = _d(request.query_params.get('to'), today)
        if end < start or (end - start).days > 400:
            raise ValidationError(_('Ask for at most a year at a time.'))
        from django.utils import translation
        lang = request.query_params.get('lang') or translation.get_language() or 'ru'
        with translation.override('en' if lang.startswith('en') else 'ru'):
            body = export.workbook(team, start, end, with_fact=request.query_params.get('fact', '1') != '0')
        resp = HttpResponse(body, content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        resp['Content-Disposition'] = f'attachment; filename="plan-{start.isoformat()}-{end.isoformat()}.xlsx"'
        return resp


class LibraryView(_PlanView):
    def get(self, request, club_id=None):
        return Response({'drills': svc.library(self.team(), _d(request.query_params.get('from')))})
