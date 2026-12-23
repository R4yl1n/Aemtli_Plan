# Datenmodelle der App "aemtli": die Ämtli einer WG und ihre wöchentliche Zuteilung (Feature F2).

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import CheckConstraint, Q, UniqueConstraint
from django.db.models.functions import Lower

from wg.models import WG


class AemtliQuerySet(models.QuerySet):
    def aktive(self):
        """Nur nicht gelöschte Ämtli. Gelöschte bleiben in der DB, damit der Verlauf vollständig bleibt."""
        return self.filter(geloescht_am__isnull=True)


class Aemtli(models.Model):
    """Eine wiederkehrende Aufgabe der WG, z.B. «Bad putzen». Wird jede Woche reihum zugeteilt (E-05)."""
    wg = models.ForeignKey(WG, on_delete=models.CASCADE, related_name="aemtli")
    bezeichnung = models.CharField(max_length=100)
    beschreibung = models.TextField(blank=True, null=True)
    # Fenster putzen braucht es nicht jede Woche. Gezählt wird ab der Erstellungswoche (siehe rotation.py).
    intervall_wochen = models.PositiveSmallIntegerField(default=1, validators=[MinValueValidator(1)])
    erstellt_am = models.DateTimeField(auto_now_add=True)
    # Löschen setzt nur dieses Datum (US-F2-01/5): Im Verlauf soll sichtbar bleiben, wer es erledigt hat
    geloescht_am = models.DateTimeField(blank=True, null=True)

    objects = AemtliQuerySet.as_manager()

    class Meta:
        # Die Reihenfolge der Ämtli bestimmt die Rotation, sie muss also stabil sein
        ordering = ["pk"]
        constraints = [
            # US-F2-01/3 auch auf DB-Ebene, gross/klein egal. Gelöschte Namen dürfen wieder verwendet werden.
            UniqueConstraint(
                Lower("bezeichnung"), "wg",
                condition=Q(geloescht_am__isnull=True),
                name="unique_aktiver_aemtli_name_pro_wg",
            ),
            # 0 hiesse "nie fällig" und würde beim Rechnen durch 0 teilen
            CheckConstraint(condition=Q(intervall_wochen__gte=1), name="intervall_mindestens_1"),
        ]

    @property
    def intervall_text(self):
        if self.intervall_wochen == 1:
            return "jede Woche"
        return f"alle {self.intervall_wochen} Wochen"

    def __str__(self):
        return self.bezeichnung


class AemtliZuteilung(models.Model):
    """Wer ein Ämtli in einer bestimmten Woche erledigen muss.
    Die Woche ist keine eigene Klasse, sondern nur ihr Montag (E-20)."""
    aemtli = models.ForeignKey(Aemtli, on_delete=models.CASCADE, related_name="zuteilungen")
    # Am Benutzer statt an der Mitgliedschaft, damit der Verlauf einen Austritt überlebt (E-19)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="aemtli_zuteilungen")
    woche_start = models.DateField()
    erledigt_am = models.DateTimeField(blank=True, null=True)
    # Offene Zuteilungen fallen weg, wenn die Person austritt oder das Ämtli gelöscht wird (E-06).
    # Ein Flag statt Löschen, weil die Woche sonst als "noch nicht geplant" gälte und neu verteilt würde.
    entfallen = models.BooleanField(default=False)

    class Meta:
        ordering = ["-woche_start", "aemtli"]
        constraints = [
            # Verhindert doppelte Zuteilungen, wenn zwei Requests dieselbe Woche gleichzeitig planen
            UniqueConstraint(fields=["aemtli", "woche_start"], name="unique_aemtli_per_week"),
        ]

    @property
    def erledigt(self):
        return self.erledigt_am is not None

    def __str__(self):
        return f"{self.aemtli} ({self.woche_start})"
