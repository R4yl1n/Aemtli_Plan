# Datenmodelle der App "wg": die WG selbst und wer darin Mitglied ist.

import secrets

from django.conf import settings
from django.db import models, transaction
from django.db.models import Q, UniqueConstraint
from django.utils import timezone

from aemtli.woche import montag                           # woche.py importiert keine Models, also kein Zirkelimport

# Ohne 0/O, 1/I/L und ohne Kleinbuchstaben: Der Code wird oft abgetippt oder vorgelesen
CODE_ZEICHEN = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
CODE_LAENGE = 8                                           # 31^8 ≈ 850 Mrd. Möglichkeiten, für eine WG-Einladung genug


def neuer_einladungscode():
    """Zufälliger 8-stelliger Code. secrets statt random, weil random vorhersagbar ist.
    Kollisionen sind sehr unwahrscheinlich, werden aber trotzdem neu gewürfelt, weil das Feld unique ist."""
    while True:
        code = "".join(secrets.choice(CODE_ZEICHEN) for _ in range(CODE_LAENGE))
        if not WG.objects.filter(einladungscode=code).exists():
            return code


class WG(models.Model):
    """Eine Wohngemeinschaft."""
    name = models.CharField(max_length=100)
    einladungscode = models.CharField(max_length=32, unique=True, default=neuer_einladungscode)
    erstellt_am = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name


class MitgliedschaftQuerySet(models.QuerySet):
    def aktive(self):
        """Nur Mitgliedschaften, die nicht beendet sind. Fast jede Abfrage braucht diesen Filter,
        weil ausgetretene Mitglieder für Historie (Ämtli, Ausgaben) in der DB bleiben."""
        return self.filter(ausgetreten_am__isnull=True)


class Mitgliedschaft(models.Model):
    """Verbindet einen Benutzer mit einer WG und legt seine Rolle fest.

    Beim Austritt wird die Zeile nicht gelöscht, sondern ausgetreten_am gesetzt. So bleiben
    vergangene Ämtli-Zuteilungen und Ausgaben einer Person zuordenbar.
    """

    class Rolle(models.TextChoices):
        ADMIN = "admin", "Admin"
        MITGLIED = "mitglied", "Mitglied"

    # Kurzformen, damit Views und Tests Mitgliedschaft.ADMIN statt Mitgliedschaft.Rolle.ADMIN schreiben können
    ADMIN = Rolle.ADMIN
    MITGLIED = Rolle.MITGLIED

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="mitgliedschaften")
    wg = models.ForeignKey(WG, on_delete=models.CASCADE, related_name="mitglieder")
    rolle = models.CharField(max_length=10, choices=Rolle.choices, default=Rolle.MITGLIED)
    beigetreten_am = models.DateTimeField(auto_now_add=True)
    ausgetreten_am = models.DateTimeField(blank=True, null=True)  # NULL = Mitgliedschaft ist aktiv

    objects = MitgliedschaftQuerySet.as_manager()

    class Meta:
        ordering = ["beigetreten_am"]  # Mitgliederliste in Beitrittsreihenfolge, unabhängig von der DB
        constraints = [
            # Regel "ein Benutzer, höchstens eine aktive WG" auf DB-Ebene. Eine Prüfung nur in der View
            # reicht nicht: zwei gleichzeitige Requests (Doppelklick) bestehen sie beide.
            UniqueConstraint(
                fields=["user"],
                condition=Q(ausgetreten_am__isnull=True),
                name="unique_active_user_membership",
            ),
        ]

    @property
    def ist_admin(self):
        return self.rolle == self.ADMIN

    @property
    def ist_aktiv(self):
        """Ausgetretene bleiben z.B. im Saldo sichtbar, solange noch Geld offen ist, und werden dort markiert."""
        return self.ausgetreten_am is None

    @property
    def name(self):
        """Anzeigename in Formularen und Saldo: Vorname, falls gesetzt, sonst Benutzername."""
        return self.user.first_name or self.user.username

    def austreten(self):
        """Beendet die Mitgliedschaft, ohne die Zeile zu löschen (Historie bleibt erhalten).
        Offene Ämtli der laufenden Woche entfallen, statt neu verteilt zu werden (E-06)."""
        with transaction.atomic():
            self.ausgetreten_am = timezone.now()
            self.save(update_fields=["ausgetreten_am"])
            self.user.aemtli_zuteilungen.filter(
                aemtli__wg=self.wg, woche_start__gte=montag(), erledigt_am__isnull=True,
            ).update(entfallen=True)

    def __str__(self):
        return f"{self.user} in {self.wg}"
