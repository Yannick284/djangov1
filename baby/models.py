import uuid

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.utils import timezone


class Child(models.Model):
    name = models.CharField("prénom", max_length=60)
    birth_date = models.DateField("date de naissance")
    caregivers = models.ManyToManyField(
        settings.AUTH_USER_MODEL, through="Caregiver", related_name="children"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "enfant"

    def __str__(self):
        return self.name


class Caregiver(models.Model):
    """Qui peut voir et saisir pour un enfant (les deux parents, une nounou...)."""

    class Role(models.TextChoices):
        PARENT = "parent", "Parent"
        HELPER = "helper", "Proche / nounou"

    child = models.ForeignKey(Child, on_delete=models.CASCADE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    role = models.CharField(max_length=10, choices=Role.choices, default=Role.PARENT)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["child", "user"], name="baby_one_caregiver_per_child"),
        ]


class Event(models.Model):
    """Une ligne du journal. Une seule table : la chronologie tient en une requête."""

    class Kind(models.TextChoices):
        BREAST = "breast", "Allaitement"
        BOTTLE = "bottle", "Biberon"
        DIAPER = "diaper", "Couche"
        SLEEP = "sleep", "Sommeil"

    class Side(models.TextChoices):
        LEFT = "L", "Gauche"
        RIGHT = "R", "Droite"

    class Milk(models.TextChoices):
        FORMULA = "formula", "Lait infantile"
        BREAST_MILK = "breast_milk", "Lait maternel"

    class Diaper(models.TextChoices):
        WET = "wet", "Mouillée"
        DIRTY = "dirty", "Sale"
        MIXED = "mixed", "Mixte"
        DRY = "dry", "Sèche"

    class Source(models.TextChoices):
        APP = "app", "Application"
        CLAUDE = "claude", "Claude (MCP)"

    # Identifiant public : évite les doublons si une saisie est envoyée deux fois.
    uid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    child = models.ForeignKey(Child, on_delete=models.CASCADE, related_name="events")
    kind = models.CharField("type", max_length=10, choices=Kind.choices)
    started_at = models.DateTimeField("début", default=timezone.now)
    ended_at = models.DateTimeField("fin", null=True, blank=True)

    # Allaitement
    left_seconds = models.PositiveIntegerField("durée gauche (s)", default=0)
    right_seconds = models.PositiveIntegerField("durée droite (s)", default=0)
    first_side = models.CharField("commencé par", max_length=1, choices=Side.choices, blank=True)
    # Biberon
    amount_ml = models.PositiveSmallIntegerField(
        "quantité (ml)", null=True, blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(500)],
    )
    milk = models.CharField("lait", max_length=12, choices=Milk.choices, blank=True)
    # Couche
    diaper = models.CharField("couche", max_length=6, choices=Diaper.choices, blank=True)

    note = models.CharField(max_length=300, blank=True)
    source = models.CharField(max_length=6, choices=Source.choices, default=Source.APP)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "événement"
        ordering = ["-started_at"]
        indexes = [models.Index(fields=["child", "-started_at"], name="baby_event_timeline")]
        constraints = [
            models.CheckConstraint(
                condition=Q(ended_at__isnull=True) | Q(ended_at__gte=F("started_at")),
                name="baby_end_after_start",
            ),
            models.CheckConstraint(
                condition=~Q(kind="bottle") | (Q(amount_ml__isnull=False) & ~Q(milk="")),
                name="baby_bottle_complete",
            ),
            models.CheckConstraint(
                condition=~Q(kind="diaper") | ~Q(diaper=""), name="baby_diaper_complete"
            ),
            # Un seul dodo "en cours" à la fois par enfant.
            models.UniqueConstraint(
                fields=["child"], condition=Q(kind="sleep", ended_at__isnull=True),
                name="baby_one_open_sleep",
            ),
        ]

    def __str__(self):
        return f"{self.get_kind_display()} {timezone.localtime(self.started_at):%d/%m %H:%M}"
