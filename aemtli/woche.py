# Rechnen mit Wochen (Montag bis Sonntag). Bewusst ohne Model-Import, damit auch wg.models
# diese Funktionen nutzen kann, ohne einen zirkulären Import zu erzeugen.

from datetime import timedelta

from django.utils import timezone


def montag(datum=None):
    """Montag der Woche, in der datum liegt. Ohne datum: Montag der laufenden Woche.
    Lokales Datum (Europe/Zurich), sonst würde die Woche in der Nacht auf Montag um 1 bzw. 2 Uhr wechseln."""
    datum = datum or timezone.localdate()
    return datum - timedelta(days=datum.weekday())


def sonntag(montag_):
    """Letzter Tag der Woche, die an montag_ beginnt."""
    return montag_ + timedelta(days=6)


def wochennummer(montag_):
    """Fortlaufende Nummer der Woche. Der 1.1. des Jahres 1 ist ein Montag (Ordinalzahl 1),
    deshalb zählt die Nummer über Jahreswechsel hinweg lückenlos weiter."""
    return (montag_.toordinal() - 1) // 7
