"""
Injury journal endpoints.

  GET    /clubs/{id}/injuries/?player=&from=&to=&current=true
  POST   /clubs/{id}/injuries/          {…, status: unavailable|modified|none, expected_return}
  GET/PATCH/DELETE /clubs/{id}/injuries/{pk}/      PATCH {return_date} closes the player's open episodes
  GET    /clubs/{id}/injuries/summary/?from=&to=   incidence, burden, regions, severity

Coaches and the sporting director see when, where on the body (region, side, tissue), the status and the
expected return. Medical staff also see the pathology, onset, mechanism, recurrence, diagnosis, notes and the
load before the injury, and each such read is audited.
"""
from datetime import date

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from api.permissions import ClubScopedMixin, HasClubCapability
from clubs.models import Player
from clubs.permissions import Cap
from core.models import AuditLog
from core.services.audit import log_event
from football.models import PlayerAvailability

from . import services as svc
from .models import Injury

COACH_FIELDS = ('id', 'player', 'player_name', 'date', 'context', 'body_region', 'side', 'tissue', 'return_date',
                'days_lost', 'severity', 'status', 'expected_return')
MEDICAL_FIELDS = COACH_FIELDS + ('pathology', 'onset', 'mechanism', 'recurrence', 'diagnosis', 'notes')


class InjuryCoachSerializer(serializers.ModelSerializer):
    player_name = serializers.CharField(source='player.display_name', read_only=True)
    days_lost = serializers.IntegerField(read_only=True)
    severity = serializers.SerializerMethodField()
    status = serializers.SerializerMethodField()
    expected_return = serializers.SerializerMethodField()

    class Meta:
        model = Injury
        fields = COACH_FIELDS
        read_only_fields = fields

    def _episode(self, obj):
        open_ = [e for e in obj.availability_episodes.all() if e.actual_return is None]
        return open_[0] if open_ else None

    def get_severity(self, obj):
        return svc.severity(obj.days_lost)

    def get_status(self, obj):
        e = self._episode(obj)
        return e.status if e else ('available' if obj.return_date else None)

    def get_expected_return(self, obj):
        e = self._episode(obj)
        return e.expected_return.isoformat() if e and e.expected_return else None


class InjuryMedicalSerializer(InjuryCoachSerializer):
    new_status = serializers.ChoiceField(choices=('unavailable', 'modified', 'none'), write_only=True, required=False)
    new_expected_return = serializers.DateField(write_only=True, required=False, allow_null=True)
    load_before = serializers.SerializerMethodField()

    class Meta(InjuryCoachSerializer.Meta):
        fields = MEDICAL_FIELDS + ('load_before', 'new_status', 'new_expected_return')
        read_only_fields = ('id', 'player_name', 'days_lost', 'severity', 'status', 'expected_return', 'load_before')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        club = self.context.get('club')
        if club is not None:
            self.fields['player'].queryset = Player.objects.filter(club=club)

    def get_load_before(self, obj):
        return svc.load_before(obj) if self.context.get('with_load', True) else None

    def validate(self, attrs):
        tissue = attrs.get('tissue', getattr(self.instance, 'tissue', None))
        pathology = attrs.get('pathology', getattr(self.instance, 'pathology', ''))
        if pathology and pathology not in svc.PATHOLOGIES.get(tissue, []):
            raise ValidationError({'pathology': _('This pathology does not belong to the chosen tissue.')})
        start = attrs.get('date', getattr(self.instance, 'date', None))
        ret = attrs.get('return_date', getattr(self.instance, 'return_date', None))
        if start and ret and ret < start:
            raise ValidationError({'return_date': _('Return date is before the injury date.')})
        if start and start > timezone.localdate():
            raise ValidationError({'date': _('The injury date is in the future.')})
        return attrs


class InjuryViewSet(ClubScopedMixin, viewsets.ModelViewSet):
    permission_classes = (HasClubCapability,)
    required_cap = Cap.VIEW_AVAILABILITY
    write_cap = Cap.EDIT_MEDICAL

    def medical(self) -> bool:
        return self.has_cap(Cap.VIEW_MEDICAL_DETAILS)

    def get_queryset(self):
        qs = Injury.objects.filter(club=self.club).select_related('player').prefetch_related('availability_episodes')
        q = self.request.query_params
        if q.get('player'):
            qs = qs.filter(player_id=q['player'])
        if q.get('from'):
            qs = qs.filter(date__gte=q['from'])
        if q.get('to'):
            qs = qs.filter(date__lte=q['to'])
        if q.get('current') == 'true':
            qs = qs.filter(return_date__isnull=True)
        return qs

    def get_serializer_class(self):
        return InjuryMedicalSerializer if self.medical() else InjuryCoachSerializer

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        if self.membership is not None:
            ctx['club'] = self.club
            ctx['with_load'] = self.action != 'list'
        return ctx

    def _audit(self, ids, op=None):
        if not ids:
            return
        if op:
            log_event(action=AuditLog.Action.MEDICAL_RECORD_CHANGED, request=self.request, club=self.club,
                      extra_info={'injury_ids': ids, 'op': op})
        elif self.medical():
            log_event(action=AuditLog.Action.MEDICAL_RECORD_VIEWED, request=self.request, club=self.club,
                      extra_info={'injury_ids': ids[:200]})

    def list(self, request, *args, **kwargs):
        response = super().list(request, *args, **kwargs)
        rows = response.data['results'] if isinstance(response.data, dict) else response.data
        self._audit([r['id'] for r in rows])
        return response

    def retrieve(self, request, *args, **kwargs):
        response = super().retrieve(request, *args, **kwargs)
        self._audit([response.data['id']])
        return response

    @transaction.atomic
    def perform_create(self, serializer):
        status = serializer.validated_data.pop('new_status', 'unavailable')
        expected = serializer.validated_data.pop('new_expected_return', None)
        inj = serializer.save(club=self.club, created_by=self.request.user)
        if status != 'none':
            PlayerAvailability.objects.filter(club=self.club, player=inj.player, actual_return__isnull=True,
                                              start_date__lte=inj.date).update(actual_return=inj.date)
            PlayerAvailability.objects.create(club=self.club, player=inj.player, injury=inj, status=status,
                                              reason=PlayerAvailability.Reason.INJURY, start_date=inj.date,
                                              expected_return=expected, actual_return=inj.return_date,
                                              diagnosis=inj.diagnosis, created_by=self.request.user)
        self._audit([inj.pk], 'create')

    @transaction.atomic
    def perform_update(self, serializer):
        status = serializer.validated_data.pop('new_status', None)
        expected = serializer.validated_data.pop('new_expected_return', None)
        inj = serializer.save()
        open_ = PlayerAvailability.objects.filter(club=self.club, injury=inj, actual_return__isnull=True)
        if inj.return_date:
            open_.update(actual_return=max(inj.return_date, inj.date))
        elif status in ('unavailable', 'modified'):
            today = timezone.localdate()
            current = open_.first()
            if current and current.status != status:
                open_.update(actual_return=today)
                current = None
            if current is None:
                PlayerAvailability.objects.create(club=self.club, player=inj.player, injury=inj, status=status,
                                                  reason=PlayerAvailability.Reason.INJURY, start_date=today,
                                                  expected_return=expected, created_by=self.request.user)
            elif expected is not None:
                open_.update(expected_return=expected)
        elif expected is not None:
            open_.update(expected_return=expected)
        self._audit([inj.pk], 'update')

    def perform_destroy(self, instance):
        self._audit([instance.pk], 'delete')
        instance.delete()

    @action(detail=False, methods=['get'])
    def summary(self, request, club_id=None):
        today = timezone.localdate()

        def d(v, default):
            try:
                return date.fromisoformat(v) if v else default
            except ValueError:
                raise ValidationError({'date': _('Use YYYY-MM-DD.')})
        start = d(request.query_params.get('from'), date(today.year, 1, 1))
        end = d(request.query_params.get('to'), today)
        if end < start or (end - start).days > 800:
            raise ValidationError(_('Ask for at most two years at a time.'))
        return Response(svc.summary(self.club, start, end, medical=self.medical(), today=today)
                        | {'pathologies': svc.PATHOLOGIES})
