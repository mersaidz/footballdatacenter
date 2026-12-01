"""
The staff's training plan: what they meant to do, written the way coaches write it.

A plan is one day of one team. The plan itself is free text; the platform reads it into
blocks (warm-up / main / final part, drill, format, pitch size, series, minutes, heart-rate
cap) so the season can be counted and compared with what OpenField measured.
"""
from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _

from clubs.models import ClubOwnedModel, Team
from football.models import TrainingSession


class TrainingPlan(ClubOwnedModel):
    class Kind(models.TextChoices):
        TRAINING = 'training', _('Training')
        RECOVERY = 'recovery', _('Recovery')
        MATCH = 'match', _('Match')
        REST = 'rest', _('Day off')
        OTHER = 'other', _('Other')

    class Stage(models.TextChoices):
        PREPARATORY = 'preparatory', _('Preparatory')
        SPECIAL = 'special', _('Special preparatory')
        COMPETITIVE = 'competitive', _('Competitive')
        TRANSITION = 'transition', _('Transition')

    class Load(models.TextChoices):
        RECOVERY = 'recovery', _('Recovery')
        LOW = 'low', _('Low')
        MEDIUM = 'medium', _('Medium')
        HIGH = 'high', _('High')
        MAX = 'max', _('Maximal')

    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name='plans')
    date = models.DateField(db_index=True)
    start_time = models.TimeField(null=True, blank=True)
    place = models.CharField(max_length=120, blank=True)
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.TRAINING)
    md_code = models.CharField(max_length=12, blank=True)
    stage = models.CharField(max_length=12, choices=Stage.choices, blank=True)
    load = models.CharField(max_length=10, choices=Load.choices, blank=True)
    focus = models.CharField(max_length=120, blank=True, help_text='Направленность: смешанная, скоростно-силовая…')
    tasks = models.TextField(blank=True)
    text = models.TextField(blank=True, help_text='The plan, as the coach writes it.')
    notes = models.TextField(blank=True, help_text='For the staff only.')
    player_note = models.CharField(max_length=300, blank=True, help_text='What players see: bring, meet at…')
    show_players = models.BooleanField(default=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')

    _club_check_fields = ('team',)

    class Meta:
        ordering = ['date', 'start_time']
        constraints = [models.UniqueConstraint(fields=['team', 'date', 'start_time'], name='one_plan_per_team_slot')]

    def __str__(self):
        return f'{self.team} {self.date} {self.md_code}'

    def sessions(self):
        """What OpenField recorded that day (a plan for a match day matches the match)."""
        qs = TrainingSession.objects.filter(team=self.team, start__date=self.date).order_by('start')
        if self.kind == self.Kind.MATCH:
            return qs.filter(session_type='match')
        return qs.exclude(session_type='match')


class PlanBlock(ClubOwnedModel):
    """One part of a plan, read from the text (and rewritten whenever the text changes)."""

    class Part(models.TextChoices):
        WARM_UP = 'warm_up', _('Warm-up')
        MAIN = 'main', _('Main part')
        FINAL = 'final', _('Final part')
        GYM = 'gym', _('Gym')

    plan = models.ForeignKey(TrainingPlan, on_delete=models.CASCADE, related_name='blocks')
    order = models.PositiveSmallIntegerField(default=0)
    part = models.CharField(max_length=8, choices=Part.choices, default=Part.MAIN)
    text = models.TextField()
    title = models.CharField(max_length=150, blank=True)
    kind = models.CharField(max_length=20, blank=True, help_text='game, rondo, possession, running, set_pieces, shooting…')
    fmt = models.CharField(max_length=30, blank=True, help_text='8х8, 5х2+ВР')
    area = models.CharField(max_length=40, blank=True, help_text='40х30 м, 1/2 поля')
    series = models.PositiveSmallIntegerField(null=True, blank=True)
    rep_min = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    rest_min = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)
    minutes = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    hr_max = models.PositiveSmallIntegerField(null=True, blank=True)

    _club_check_fields = ('plan',)

    class Meta:
        ordering = ['plan', 'order']
