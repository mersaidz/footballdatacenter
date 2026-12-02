"""
Injury journal, classified the way the IOC consensus statement asks
(Bahr et al., Br J Sports Med 2020;54:372-389) and as UEFA's elite club injury study counts
(Waldén, Hägglund, Ekstrand): region, tissue and pathology, onset, mechanism, match or training,
new or subsequent, and time loss in days until full return.

An injury may span several availability episodes (out → modified training → back): they point to it
through PlayerAvailability.injury. The diagnosis and notes are encrypted; who sees what is in medical.api.
"""
from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from clubs.models import ClubOwnedModel, Player
from core.crypto import EncryptedTextField


class Injury(ClubOwnedModel):
    class Context(models.TextChoices):
        MATCH = 'match', _('Match')
        TRAINING = 'training', _('Training')
        OTHER = 'other', _('Outside football')

    class Region(models.TextChoices):
        HEAD = 'head', _('Head')
        NECK = 'neck', _('Neck')
        SHOULDER = 'shoulder', _('Shoulder')
        UPPER_ARM = 'upper_arm', _('Upper arm')
        ELBOW = 'elbow', _('Elbow')
        FOREARM = 'forearm', _('Forearm')
        WRIST = 'wrist', _('Wrist')
        HAND = 'hand', _('Hand')
        CHEST = 'chest', _('Chest')
        THORACIC = 'thoracic_spine', _('Thoracic spine')
        LUMBAR = 'lumbosacral', _('Lumbosacral')
        ABDOMEN = 'abdomen', _('Abdomen')
        HIP_GROIN = 'hip_groin', _('Hip / groin')
        THIGH = 'thigh', _('Thigh')
        KNEE = 'knee', _('Knee')
        LOWER_LEG = 'lower_leg', _('Lower leg')
        ANKLE = 'ankle', _('Ankle')
        FOOT = 'foot', _('Foot')
        NOT_SPECIFIC = 'region_unspecified', _('Not specific')

    class Side(models.TextChoices):
        LEFT = 'left', _('Left')
        RIGHT = 'right', _('Right')
        BOTH = 'both', _('Both')
        CENTRAL = 'central', _('Central')

    class Tissue(models.TextChoices):
        MUSCLE_TENDON = 'muscle_tendon', _('Muscle / tendon')
        LIGAMENT = 'ligament_joint', _('Ligament / joint capsule')
        BONE = 'bone', _('Bone')
        CARTILAGE = 'cartilage', _('Cartilage / synovium / bursa')
        NERVOUS = 'nervous', _('Nervous')
        SUPERFICIAL = 'superficial', _('Superficial tissue / skin')
        VESSELS = 'vessels', _('Vessels')
        NOT_SPECIFIC = 'tissue_unspecified', _('Not specific')

    class Onset(models.TextChoices):
        ACUTE = 'acute', _('Sudden')
        REPETITIVE_GRADUAL = 'gradual', _('Gradual (overuse)')
        REPETITIVE_SUDDEN = 'repetitive_sudden', _('Sudden on top of overuse')

    class Mechanism(models.TextChoices):
        NON_CONTACT = 'non_contact', _('Non-contact')
        INDIRECT = 'indirect_contact', _('Indirect contact')
        DIRECT = 'direct_contact', _('Direct contact')

    class Recurrence(models.TextChoices):
        NEW = 'new', _('New')
        RECURRENCE = 'recurrence', _('Recurrence (same site and type, after full return)')
        EXACERBATION = 'exacerbation', _('Exacerbation (before full return)')

    player = models.ForeignKey(Player, on_delete=models.CASCADE, related_name='injuries')
    date = models.DateField(db_index=True)
    context = models.CharField(max_length=10, choices=Context.choices)
    body_region = models.CharField(max_length=20, choices=Region.choices)
    side = models.CharField(max_length=8, choices=Side.choices, blank=True)
    tissue = models.CharField(max_length=20, choices=Tissue.choices)
    pathology = models.CharField(max_length=30, blank=True, help_text='See medical.services.PATHOLOGIES')
    onset = models.CharField(max_length=20, choices=Onset.choices, default=Onset.ACUTE)
    mechanism = models.CharField(max_length=20, choices=Mechanism.choices, blank=True)
    recurrence = models.CharField(max_length=14, choices=Recurrence.choices, default=Recurrence.NEW)
    return_date = models.DateField(null=True, blank=True, help_text='Full return to training and match play')

    diagnosis = EncryptedTextField(blank=True, default='')
    notes = EncryptedTextField(blank=True, default='')
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')

    _club_check_fields = ('player',)

    class Meta:
        ordering = ['-date', '-pk']
        verbose_name_plural = 'injuries'
        constraints = [models.CheckConstraint(condition=Q(return_date__isnull=True) | Q(return_date__gte=models.F('date')),
                                              name='injury_return_after_date')]

    @property
    def days_lost(self) -> int | None:
        """Days from the injury to full return (IOC: the day of injury not counted). None while still out."""
        return (self.return_date - self.date).days if self.return_date else None

    def __str__(self):
        return f'{self.player} {self.date} {self.body_region}'
