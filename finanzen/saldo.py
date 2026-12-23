# Berechnungen für Feature F3: Ausgaben aufteilen und Saldo "wer schuldet wem".
# Der Saldo wird nie gespeichert, sondern immer aus Anteilen und Rückzahlungen berechnet.
# So stimmt er nach jeder neuen, geänderten oder gelöschten Ausgabe automatisch (US-F3-02).

from decimal import Decimal

from django.db import transaction                         # Mehrere Speichervorgänge "alles oder nichts"
from django.db.models import Sum                          # Summe direkt in der Datenbank berechnen

from wg.models import Mitgliedschaft

from .models import Artikel, Ausgabe, Ausgabenanteil, Rueckzahlung

NULL = Decimal("0.00")


def aufteilen(betrag, personen):
    """Teilt einen Betrag gleichmässig und auf den Rappen genau auf.
    Beispiel: CHF 10.00 auf 3 Personen -> 3.34, 3.33, 3.33 (Summe = 10.00).
    Gibt eine Liste von (person, anteil) zurück."""
    rappen = int(betrag * 100)                            # In Rappen rechnen, dann gibt es keine Kommastellen
    grundbetrag, rest = divmod(rappen, len(personen))     # z.B. 1000 / 3 = 333, Rest 1
    ergebnis = []
    for i, person in enumerate(personen):
        anteil = grundbetrag + (1 if i < rest else 0)     # Die ersten 'rest' Personen bekommen 1 Rappen mehr
        ergebnis.append((person, Decimal(anteil) / 100))
    return ergebnis


@transaction.atomic                                       # Ausgabe und Anteile werden zusammen gespeichert oder gar nicht
def ausgabe_speichern(ausgabe, beteiligte):
    """Speichert eine Ausgabe und (neu) ihre Anteile für die ausgewählten Personen."""
    ausgabe.save()
    ausgabe.anteile.all().delete()                        # Beim Bearbeiten alte Anteile ersetzen
    for person, anteil in aufteilen(ausgabe.betrag, list(beteiligte)):
        Ausgabenanteil.objects.create(ausgabe=ausgabe, schuldner=person, betrag=anteil)
    return ausgabe


def _summe(queryset):
    """Summe der Beträge oder 0.00, falls es keine Einträge gibt.
    quantize rundet auf Rappen, weil SQLite bei Summen sonst viele Nachkommastellen liefert."""
    summe = queryset.aggregate(s=Sum("betrag"))["s"] or NULL
    return Decimal(summe).quantize(Decimal("0.01"))


def saldo_zwischen(a, b):
    """Saldo von Person a gegenüber Person b.
    Positiv = b schuldet a diesen Betrag. Negativ = a schuldet b.
    Formel aus der Doku: Anteile von b an Ausgaben, die a bezahlt hat
                         - Anteile von a an Ausgaben, die b bezahlt hat
                         + Rückzahlungen von a an b - Rückzahlungen von b an a"""
    b_schuldet_a = _summe(Ausgabenanteil.objects.filter(ausgabe__bezahlt_von=a, schuldner=b))
    a_schuldet_b = _summe(Ausgabenanteil.objects.filter(ausgabe__bezahlt_von=b, schuldner=a))
    a_an_b = _summe(Rueckzahlung.objects.filter(von=a, an=b))
    b_an_a = _summe(Rueckzahlung.objects.filter(von=b, an=a))
    return b_schuldet_a - a_schuldet_b + a_an_b - b_an_a


def saldi_fuer(ich):
    """Saldo von 'ich' gegenüber allen anderen Personen der WG.
    Ausgetretene erscheinen nur, solange noch ein offener Betrag besteht."""
    andere = Mitgliedschaft.objects.filter(wg=ich.wg).exclude(pk=ich.pk).select_related("user")
    ergebnis = []
    for person in andere:
        betrag = saldo_zwischen(ich, person)
        if person.ist_aktiv or betrag != 0:
            ergebnis.append({"person": person, "betrag": betrag, "betrag_abs": abs(betrag)})
    return ergebnis


def gesamtsaldo(ich):
    """Summe aller Saldi einer Person (positiv = bekommt insgesamt Geld)."""
    return sum((s["betrag"] for s in saldi_fuer(ich)), NULL)


def finanzen_der_wg_loeschen(wg):
    """Löscht alle Finanzdaten einer WG, bevor die WG selbst gelöscht wird.
    Nötig, weil Ausgaben, Zahlungen und gekaufte Artikel die Mitgliedschaft per PROTECT schützen:
    Ein einfaches wg.delete() bricht sonst mit ProtectedError ab. Artikel hängen zwar per CASCADE
    an der WG, Django prüft PROTECT aber trotzdem. Anteile verschwinden per CASCADE mit der Ausgabe."""
    Artikel.objects.filter(wg=wg).delete()
    Rueckzahlung.objects.filter(von__wg=wg).delete()
    Ausgabe.objects.filter(bezahlt_von__wg=wg).delete()
