import uuid
from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.utils import timezone


class Child(models.Model):
    name = models.CharField("first name", max_length=60)
    birth_date = models.DateField("birth date")
    sex = models.CharField(max_length=1, choices=[("M", "Boy"), ("F", "Girl")], blank=True)
    caregivers = models.ManyToManyField(
        settings.AUTH_USER_MODEL, through="Caregiver", related_name="children"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = "children"

    def __str__(self):
        return self.name


class Caregiver(models.Model):
    """Qui peut voir et saisir pour un enfant (les deux parents, une nounou...)."""

    class Role(models.TextChoices):
        PARENT = "parent", "Parent"
        HELPER = "helper", "Relative / nanny"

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
        BREAST = "breast", "Breastfeed"
        BOTTLE = "bottle", "Bottle"
        DIAPER = "diaper", "Diaper"
        SLEEP = "sleep", "Sleep"

    class Side(models.TextChoices):
        LEFT = "L", "Left"
        RIGHT = "R", "Right"

    class Milk(models.TextChoices):
        FORMULA = "formula", "Formula"
        BREAST_MILK = "breast_milk", "Breast milk"

    class Diaper(models.TextChoices):
        WET = "wet", "Wet"
        DIRTY = "dirty", "Dirty"
        MIXED = "mixed", "Mixed"
        DRY = "dry", "Dry"

    class Source(models.TextChoices):
        APP = "app", "App"
        CLAUDE = "claude", "Claude (MCP)"

    # Identifiant public : évite les doublons si une saisie est envoyée deux fois.
    uid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    child = models.ForeignKey(Child, on_delete=models.CASCADE, related_name="events")
    kind = models.CharField("type", max_length=10, choices=Kind.choices)
    started_at = models.DateTimeField("start", default=timezone.now)
    ended_at = models.DateTimeField("end", null=True, blank=True)

    # Allaitement
    left_seconds = models.PositiveIntegerField("left duration (s)", default=0)
    right_seconds = models.PositiveIntegerField("right duration (s)", default=0)
    first_side = models.CharField("started on", max_length=1, choices=Side.choices, blank=True)
    # Biberon
    amount_ml = models.PositiveSmallIntegerField(
        "amount (ml)", null=True, blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(500)],
    )
    milk = models.CharField("milk", max_length=12, choices=Milk.choices, blank=True)
    # Couche
    diaper = models.CharField("diaper", max_length=6, choices=Diaper.choices, blank=True)

    note = models.CharField(max_length=300, blank=True)
    source = models.CharField(max_length=6, choices=Source.choices, default=Source.APP)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "event"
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


class Measurement(models.Model):
    child = models.ForeignKey(Child, on_delete=models.CASCADE, related_name="measurements")
    measured_on = models.DateField("date")
    weight_kg = models.DecimalField(
        "weight (kg)", max_digits=5, decimal_places=3, null=True, blank=True,
        validators=[MinValueValidator(Decimal("0.5")), MaxValueValidator(Decimal("40"))],
    )
    length_cm = models.DecimalField(
        "length / height (cm)", max_digits=4, decimal_places=1, null=True, blank=True,
        validators=[MinValueValidator(Decimal("25")), MaxValueValidator(Decimal("130"))],
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        ordering = ["-measured_on"]
        constraints = [
            models.UniqueConstraint(fields=["child", "measured_on"], name="baby_one_measure_per_day"),
        ]

    def __str__(self):
        return f"{self.child} {self.measured_on}"
