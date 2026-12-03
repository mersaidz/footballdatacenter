"""
Sporting director's overview.

  GET /clubs/{id}/director/?from=&to=          season overview (default: 1 January to today)
  GET /clubs/{id}/reports/director.pdf?from=&to=&lang=   the same on paper, for the board or the owner

Everyone who sees physical load may open it; it holds no diagnoses and no questionnaire answers.
"""
from datetime import date

from django.utils import timezone, translation
from django.utils.translation import gettext as _
from rest_framework import generics
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response

from api.permissions import ClubScopedMixin, HasClubCapability
from clubs.permissions import Cap
from football.services import performance as perf

from . import services as svc


def period(params):
    today = timezone.localdate()
    try:
        start = date.fromisoformat(params['from']) if params.get('from') else date(today.year, 1, 1)
        end = date.fromisoformat(params['to']) if params.get('to') else today
    except ValueError:
        raise ValidationError({'date': _('Use YYYY-MM-DD.')})
    if end < start or (end - start).days > 400:
        raise ValidationError(_('Ask for at most a year at a time.'))
    return start, end


class _View(ClubScopedMixin, generics.GenericAPIView):
    permission_classes = (HasClubCapability,)
    required_cap = Cap.VIEW_PHYSICAL_LOAD

    def data(self, request):
        if perf.own_team(self.club) is None:
            raise NotFound(_('The club has no own team yet: run a sync first.'))
        return svc.overview(self.club, *period(request.query_params))


class OverviewView(_View):
    def get(self, request, club_id=None):
        return Response(self.data(request))


class ReportView(_View):
    def get(self, request, club_id=None):
        from django.http import HttpResponse
        from . import report
        lang = request.query_params.get('lang') or (translation.get_language() or 'ru')[:2]
        with translation.override(lang):
            body = report.pdf(self.data(request), self.club, lang)
        resp = HttpResponse(body, content_type='application/pdf')
        resp['Content-Disposition'] = f'attachment; filename="director-{request.query_params.get("to") or timezone.localdate().isoformat()}.pdf"'
        return resp
