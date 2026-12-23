# Wöchentliche Rotation der Ämtli (US-F2-04, E-05, E-06).
#
# Regel: Ämtli Nr. i (in Erfassungsreihenfolge) geht in Woche k an Person Nr. (i + k) mod n,
# wobei die Personen in Beitrittsreihenfolge stehen. Dadurch erhält jedes Ämtli jede Woche die
# nächste Person, und bei gleich vielen Ämtli wie Personen hat nach n Wochen jede Person jedes
# Ämtli genau einmal gemacht.
#
# Intervall: Ein Ämtli mit Intervall x ist nur in jeder x-ten Woche ab seiner Erstellungswoche fällig.
# Statt der Wochennummer zählt dann die Wochennummer // x: Sie wächst zwischen zwei fälligen Wochen
# genau um 1, also rückt das Ämtli pro Vorkommen eine Person weiter. Mit x = 1 ist das die alte Regel.
# Ohne diese Teilung landete «alle 3 Wochen» in einer 3er-WG immer bei derselben Person.
#
# Es gibt keinen Hintergrund-Job (E-16: keine externen Dienste). Eine Woche wird geplant, sobald
# jemand aus der WG sie zum ersten Mal ansieht. Da die Formel nur von der Wochennummer abhängt,
# bleibt die Rotation auch dann korrekt, wenn eine Woche lang niemand die App öffnet.

from datetime import datetime, time

from django.utils import timezone

from .models import AemtliZuteilung
from .woche import montag as aktueller_montag, wochennummer


def ist_faellig(aemtli, montag):
    """True, wenn das Ämtli in der Woche ab montag gemacht werden muss.
    Vor der Erstellungswoche nie, sonst würde die Vorschau ein Ämtli zeigen, das es noch nicht gab."""
    wochen = (montag - aktueller_montag(timezone.localdate(aemtli.erstellt_am))).days // 7
    return wochen >= 0 and wochen % aemtli.intervall_wochen == 0


def planbare_personen(wg, montag):
    """Benutzer, die in der Woche ab montag Ämtli erhalten, in Beitrittsreihenfolge.

    Nur wer schon vor Wochenbeginn Mitglied war, damit niemand mitten in der Woche ein Ämtli
    erhält (E-06). Ausnahme ist die Gründungswoche: Dann war noch niemand vorher dabei, und ohne
    die Ausnahme blieben die ersten Ämtli eine Woche lang unverteilt."""
    wochenbeginn = timezone.make_aware(datetime.combine(montag, time.min))
    aktive = list(wg.mitglieder.aktive().select_related("user").order_by("beigetreten_am", "pk"))
    schon_dabei = [m.user for m in aktive if m.beigetreten_am < wochenbeginn]
    return schon_dabei or [m.user for m in aktive]


def _person(aemtli, index, personen, montag):
    return personen[(index + wochennummer(montag) // aemtli.intervall_wochen) % len(personen)]


def _zuteilung(aemtli, index, personen, montag):
    return AemtliZuteilung(aemtli=aemtli, user=_person(aemtli, index, personen, montag), woche_start=montag)


def woche_planen(wg, montag=None):
    """Teilt alle Ämtli der WG für eine Woche zu, falls diese Woche noch nicht geplant ist.

    Eine bereits geplante Woche wird nie neu verteilt: So bleibt die laufende Woche stabil,
    auch wenn jemand beitritt oder austritt (E-06)."""
    montag = montag or aktueller_montag()
    if AemtliZuteilung.objects.filter(aemtli__wg=wg, woche_start=montag).exists():
        return
    aemtli = list(wg.aemtli.aktive())
    personen = planbare_personen(wg, montag)
    if not aemtli or not personen:
        return
    # ignore_conflicts: Planen zwei Requests gleichzeitig, berechnen beide dasselbe Ergebnis,
    # und der UniqueConstraint verwirft die Kopie, statt einen Fehler auszulösen
    AemtliZuteilung.objects.bulk_create(
        [_zuteilung(a, i, personen, montag) for i, a in enumerate(aemtli) if ist_faellig(a, montag)],
        ignore_conflicts=True,
    )


def neues_aemtli_einplanen(aemtli):
    """Teilt ein neu erfasstes Ämtli schon für die laufende Woche zu (US-F2-01/1).
    Auch nach dem Bearbeiten aufgerufen: Wird das Intervall so geändert, dass das Ämtli diese Woche
    fällig ist, soll es nicht erst nächste Woche auftauchen. Eine bestehende Zuteilung bleibt."""
    montag = aktueller_montag()
    woche_planen(aemtli.wg, montag)                       # Plant es mit, falls die Woche noch leer war
    if not ist_faellig(aemtli, montag) or aemtli.zuteilungen.filter(woche_start=montag).exists():
        return
    alle = list(aemtli.wg.aemtli.aktive())
    personen = planbare_personen(aemtli.wg, montag)
    AemtliZuteilung.objects.bulk_create(
        [_zuteilung(aemtli, alle.index(aemtli), personen, montag)],
        ignore_conflicts=True,
    )


def vorschau(wg, montag):
    """Wer in einer künftigen Woche welches Ämtli hat, als Liste (ämtli, user), ohne etwas zu speichern.
    Speichern ginge nicht: Wer bis dahin beitritt oder austritt, würde nicht mehr berücksichtigt.
    Ist die Woche schon geplant, gilt der gespeicherte Plan (z.B. nach Umteilen)."""
    geplant = (AemtliZuteilung.objects
               .filter(aemtli__wg=wg, woche_start=montag, entfallen=False, aemtli__geloescht_am__isnull=True)
               .select_related("aemtli", "user"))
    if geplant.exists():
        return [(z.aemtli, z.user) for z in geplant]
    personen = planbare_personen(wg, montag)
    if not personen:
        return []
    return [(a, _person(a, i, personen, montag))
            for i, a in enumerate(wg.aemtli.aktive()) if ist_faellig(a, montag)]
