# Datenmodelle der App "finanzen": gemeinsame Ausgaben, Anteile, Rückzahlungen (F3) und die Einkaufsliste (F4).
# Alle Beträge sind in CHF und werden als DecimalField gespeichert (kein FloatField -> keine Rundungsfehler).

from decimal import Decimal                               # Exakte Dezimalzahlen für Geldbeträge

from django.core.validators import MinValueValidator     # Prüft im Formular, dass ein Betrag nicht zu klein ist
from django.db import models

from wg.models import Mitgliedschaft, WG

RAPPEN = Decimal("0.01")                                  # Kleinster Betrag in CHF


class Ausgabe(models.Model):
    """Ein Betrag, den eine Person für die WG bezahlt hat, z.B. die Rechnung vom gemeinsamen Znacht."""
    beschreibung = models.CharField(max_length=200)       # z.B. "Znacht Pizza" (Pflicht)
    betrag = models.DecimalField(                         # Gesamtbetrag in CHF, z.B. 45.50
        max_digits=10, decimal_places=2,
        validators=[MinValueValidator(RAPPEN)],           # muss grösser als 0 sein
    )
    datum = models.DateField()                            # Datum des Einkaufs
    bezahlt_von = models.ForeignKey(                      # Wer hat bezahlt?
        Mitgliedschaft, on_delete=models.PROTECT, related_name="bezahlte_ausgaben",
    )
    erfasst_von = models.ForeignKey(                      # Wer hat die Ausgabe eingetragen? (darf sie bearbeiten/löschen)
        Mitgliedschaft, on_delete=models.PROTECT, related_name="erfasste_ausgaben",
    )
    erfasst_am = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-datum", "-erfasst_am"]              # Neueste zuerst
        constraints = [
            models.CheckConstraint(condition=models.Q(betrag__gt=0), name="ausgabe_betrag_positiv"),
        ]

    def __str__(self):
        return f"{self.beschreibung} (CHF {self.betrag})"


class Ausgabenanteil(models.Model):
    """Der Teil einer Ausgabe, den eine Person übernimmt. Wird gespeichert, damit die Summe auf den Rappen stimmt."""
    ausgabe = models.ForeignKey(
        Ausgabe, on_delete=models.CASCADE, related_name="anteile",  # Ausgabe gelöscht -> Anteile auch
    )
    schuldner = models.ForeignKey(                        # Wer trägt diesen Anteil?
        Mitgliedschaft, on_delete=models.PROTECT, related_name="anteile",
    )
    betrag = models.DecimalField(max_digits=10, decimal_places=2)  # Anteil in CHF (>= 0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["ausgabe", "schuldner"], name="ein_anteil_pro_person"),
            models.CheckConstraint(condition=models.Q(betrag__gte=0), name="anteil_nicht_negativ"),
        ]

    def __str__(self):
        return f"{self.schuldner.name}: CHF {self.betrag}"


class Rueckzahlung(models.Model):
    """Eine Zahlung ausserhalb der App (bar, Twint), mit der Schulden beglichen werden (US-F3-03)."""
    von = models.ForeignKey(Mitgliedschaft, on_delete=models.PROTECT, related_name="geleistete_rueckzahlungen")
    an = models.ForeignKey(Mitgliedschaft, on_delete=models.PROTECT, related_name="erhaltene_rueckzahlungen")
    betrag = models.DecimalField(
        max_digits=10, decimal_places=2,
        validators=[MinValueValidator(RAPPEN)],           # muss grösser als 0 sein
    )
    datum = models.DateField()                            # Datum der Zahlung
    erfasst_am = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-datum", "-erfasst_am"]
        constraints = [
            models.CheckConstraint(condition=models.Q(betrag__gt=0), name="rueckzahlung_betrag_positiv"),
            models.CheckConstraint(                       # Man kann sich nicht selbst etwas zurückzahlen
                condition=~models.Q(von=models.F("an")), name="rueckzahlung_nicht_an_sich_selbst",
            ),
        ]

    def __str__(self):
        return f"{self.von.name} -> {self.an.name}: CHF {self.betrag}"


class Artikel(models.Model):
    """Ein Eintrag auf der gemeinsamen Einkaufsliste der WG (F4)."""
    wg = models.ForeignKey(WG, on_delete=models.CASCADE, related_name="artikel")
    bezeichnung = models.CharField(max_length=100)        # z.B. "Milch" (Pflicht)
    menge = models.CharField(max_length=50, blank=True)   # Optionaler Freitext, z.B. "2 Pack"
    erfasst_am = models.DateTimeField(auto_now_add=True)
    gekauft_am = models.DateTimeField(null=True, blank=True)  # Leer = offen, gesetzt = gekauft
    gekauft_von = models.ForeignKey(                      # Wer hat abgehakt? (US-F4-02)
        Mitgliedschaft, null=True, blank=True, on_delete=models.PROTECT, related_name="gekaufte_artikel",
    )
    ausgabe = models.ForeignKey(                          # Gesetzt, wenn der Artikel in eine Ausgabe umgewandelt wurde
        Ausgabe, null=True, blank=True,
        on_delete=models.SET_NULL,                        # Ausgabe gelöscht -> Artikel kann erneut umgewandelt werden
        related_name="artikel",
    )

    class Meta:
        ordering = ["erfasst_am", "id"]
        verbose_name_plural = "Artikel"

    @property
    def ist_gekauft(self):
        return self.gekauft_am is not None

    def __str__(self):
        return self.bezeichnung
