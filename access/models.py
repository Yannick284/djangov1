from django.core.exceptions import ValidationError
from django.db import models

# Groupe des personnes de confiance, à gérer depuis l'admin.
CLOSE_GROUP = "Proches"


class Level(models.IntegerChoices):
    PUBLIC = 0, "Tout le monde"
    MEMBER = 10, "Tout compte connecté"
    CLOSE = 20, "Proches"
    ADMIN = 30, "Moi seul (administrateur)"


class Section(models.TextChoices):
    ARTICLES = "articles", "Articles"
    CV = "cv", "CV"
    REELS = "reels", "Reels"
    IMMO = "immo", "Immo"
    DIVIDENDS = "dividends", "Dividendes"
    BABY = "baby", "Baby"


# Valeurs de départ. Dans les outils, chacun ne voit de toute façon que ses propres données.
DEFAULTS = {
    Section.ARTICLES: Level.ADMIN,
    Section.CV: Level.CLOSE,
    Section.REELS: Level.MEMBER,
    Section.IMMO: Level.MEMBER,
    Section.DIVIDENDS: Level.MEMBER,
    Section.BABY: Level.MEMBER,
}


class SectionAccess(models.Model):
    section = models.CharField("rubrique", max_length=20, choices=Section.choices, unique=True)
    minimum = models.PositiveSmallIntegerField("visible par", choices=Level.choices)

    class Meta:
        verbose_name = "accès à une rubrique"
        verbose_name_plural = "accès aux rubriques"
        ordering = ["section"]

    def __str__(self):
        return self.get_section_display()

    def clean(self):
        if self.minimum == Level.PUBLIC and self.section not in (Section.CV, Section.ARTICLES):
            raise ValidationError({"minimum": "Les outils demandent toujours un compte."})
