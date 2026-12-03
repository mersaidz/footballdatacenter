"""
Pitch zones of a match: distance, high-speed running and sprint by half, half of the pitch, third and channel,
per player, from OpenField's 10 Hz positions. Only the totals are kept (one row per player per match); the 10 Hz
stream is read, counted and dropped.

A venue is three corners of the pitch (OpenField's venue in the API carries no corners), entered once.
"""
import math

from django.db import models
from django.utils.translation import gettext_lazy as _

from clubs.models import ClubOwnedModel, Player
from football.models import Match, TrainingSession

M_PER_DEG_LAT = 110574.0


class Venue(ClubOwnedModel):
    name = models.CharField(max_length=120)
    is_home = models.BooleanField(default=False, help_text=_("The club's own ground: used when a match has no venue set"))
    # BL and BR: the two corners on one touchline (one at each goal line); TL: across the pitch from BL.
    bl_lat = models.FloatField()
    bl_lon = models.FloatField()
    br_lat = models.FloatField()
    br_lon = models.FloatField()
    tl_lat = models.FloatField()
    tl_lon = models.FloatField()

    class Meta:
        ordering = ['-is_home', 'name']

    def geometry(self) -> dict:
        kx = math.cos(math.radians(self.bl_lat)) * 111320.0
        le, ln = (self.br_lon - self.bl_lon) * kx, (self.br_lat - self.bl_lat) * M_PER_DEG_LAT
        we, wn = (self.tl_lon - self.bl_lon) * kx, (self.tl_lat - self.bl_lat) * M_PER_DEG_LAT
        length, width = math.hypot(le, ln), math.hypot(we, wn)
        angle = math.degrees(math.acos(max(-1, min(1, (le * we + ln * wn) / (length * width))))) if length and width else 0
        return {'kx': kx, 'le': le, 'ln': ln, 'we': we, 'wn': wn, 'length': length, 'width': width, 'angle': angle,
                'tl_left': le * wn - ln * we > 0}

    def issues(self) -> list[str]:
        g = self.geometry()
        issues = []
        if not 90 <= g['length'] <= 120:
            issues.append('length')
        if not 45 <= g['width'] <= 90:
            issues.append('width')
        if abs(g['angle'] - 90) > 3:
            issues.append('angle')
        return issues

    def __str__(self):
        return self.name


class MatchZones(ClubOwnedModel):
    class Attack(models.TextChoices):
        TOWARDS_BR = 'br', _('Towards BR in the 1st half')
        TOWARDS_BL = 'bl', _('Towards BL in the 1st half')

    class Source(models.TextChoices):
        KICKOFF = 'kickoff', _('Kick-off line-up')
        GOALKEEPER = 'goalkeeper', _('Goalkeeper position')
        MANUAL = 'manual', _('Set by staff')

    training_session = models.OneToOneField(TrainingSession, on_delete=models.CASCADE, null=True, blank=True, related_name='zones')
    match = models.OneToOneField(Match, on_delete=models.CASCADE, null=True, blank=True, related_name='zones')
    venue = models.ForeignKey(Venue, on_delete=models.PROTECT, related_name='matches')
    attack_first = models.CharField(max_length=2, choices=Attack.choices)
    direction_source = models.CharField(max_length=12, choices=Source.choices)
    direction_checked = models.BooleanField(default=True, help_text='Both halves agreed (kick-off) or the staff set it')
    attack_override = models.CharField(max_length=2, choices=Attack.choices, blank=True)
    hsr_kmh = models.FloatField()
    sprint_kmh = models.FloatField()
    computed_at = models.DateTimeField(auto_now=True)

    _club_check_fields = ('training_session', 'match', 'venue')


class PlayerZones(ClubOwnedModel):
    parent = models.ForeignKey(MatchZones, on_delete=models.CASCADE, related_name='players')
    player = models.ForeignKey(Player, on_delete=models.CASCADE, related_name='zones')
    values = models.JSONField(default=dict, help_text='{"dist"|"hsr"|"spr": {zone: metres}}')
    rows = models.PositiveIntegerField(default=0)
    no_gps_rows = models.PositiveIntegerField(default=0)

    _club_check_fields = ('player',)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['parent', 'player'], name='one_zone_row_per_player')]
