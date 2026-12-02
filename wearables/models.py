"""
A player's own wearable (Whoop, Oura), connected by the player himself from his personal link: the OAuth
consent on the provider's page is his consent. Tokens are encrypted at rest. One row per player per night
holds what the morning status needs: HRV, resting heart rate, the provider's recovery / readiness score
and sleep. These are health data: only S&C and medical staff see the values (Cap.VIEW_WELLNESS_DETAILS).
"""
import secrets
from datetime import timedelta

from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from clubs.models import ClubOwnedModel, Player
from core.crypto import EncryptedTextField


class Provider(models.TextChoices):
    WHOOP = 'whoop', 'Whoop'
    OURA = 'oura', 'Oura'


class WearableConnection(ClubOwnedModel):
    player = models.ForeignKey(Player, on_delete=models.CASCADE, related_name='wearables')
    provider = models.CharField(max_length=10, choices=Provider.choices)
    access_token = EncryptedTextField(blank=True, default='')
    refresh_token = EncryptedTextField(blank=True, default='')
    token_expires = models.DateTimeField(null=True, blank=True)
    scopes = models.JSONField(default=list, blank=True)
    is_active = models.BooleanField(default=True)
    last_sync_at = models.DateTimeField(null=True, blank=True)
    last_error = models.CharField(max_length=300, blank=True)

    _club_check_fields = ('player',)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['player', 'provider'], name='one_connection_per_provider')]

    @property
    def token_valid(self) -> bool:
        return bool(self.access_token) and (self.token_expires is None or self.token_expires > timezone.now() + timedelta(minutes=2))

    def __str__(self):
        return f'{self.player} · {self.provider}'


class WearableAuthState(models.Model):
    """The OAuth `state`: single use, 15 minutes, tells the callback which player is connecting."""
    state = models.CharField(max_length=64, unique=True)
    player = models.ForeignKey(Player, on_delete=models.CASCADE, related_name='+')
    provider = models.CharField(max_length=10, choices=Provider.choices)
    created_at = models.DateTimeField(auto_now_add=True)

    TTL = timedelta(minutes=15)

    @classmethod
    def issue(cls, player, provider) -> str:
        cls.objects.filter(created_at__lt=timezone.now() - cls.TTL).delete()
        state = secrets.token_urlsafe(32)
        cls.objects.create(state=state, player=player, provider=provider)
        return state

    @classmethod
    def take(cls, state: str):
        row = cls.objects.select_related('player').filter(state=state or '', created_at__gte=timezone.now() - cls.TTL).first()
        if row:
            cls.objects.filter(pk=row.pk).delete()
        return row


class WearableDaily(ClubOwnedModel):
    player = models.ForeignKey(Player, on_delete=models.CASCADE, related_name='wearable_days')
    provider = models.CharField(max_length=10, choices=Provider.choices)
    date = models.DateField(db_index=True, help_text='The morning the night ended')
    hrv_ms = models.DecimalField(max_digits=6, decimal_places=1, null=True, blank=True, help_text='RMSSD, ms')
    rhr = models.PositiveSmallIntegerField(null=True, blank=True, help_text='Resting / lowest night heart rate, bpm')
    recovery_score = models.PositiveSmallIntegerField(null=True, blank=True, help_text=_('Whoop recovery or Oura readiness, 0–100'))
    sleep_minutes = models.PositiveSmallIntegerField(null=True, blank=True)
    sleep_score = models.PositiveSmallIntegerField(null=True, blank=True)
    respiratory_rate = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)
    spo2 = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)
    skin_temp_delta = models.DecimalField(max_digits=4, decimal_places=2, null=True, blank=True)

    _club_check_fields = ('player',)

    class Meta:
        ordering = ['-date']
        constraints = [models.UniqueConstraint(fields=['player', 'provider', 'date'], name='one_wearable_day')]
