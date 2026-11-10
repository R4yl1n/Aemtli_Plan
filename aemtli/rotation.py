# Wöchentliche Rotation der Ämtli (US-F2-04, E-05, E-06).
#
# Regel: Ämtli Nr. i (in Erfassungsreihenfolge) geht in Woche k an Person Nr. (i + k) mod n,
# wobei die Personen in Beitrittsreihenfolge stehen. Dadurch erhält jedes Ämtli jede Woche die
# nächste Person, und bei gleich vielen Ämtli wie Personen hat nach n Wochen jede Person jedes
# Ämtli genau einmal gemacht.
#
# Es gibt keinen Hintergrund-Job (E-16: keine externen Dienste). Eine Woche wird geplant, sobald
# jemand aus der WG sie zum ersten Mal ansieht. Da die Formel nur von der Wochennummer abhängt,
# bleibt die Rotation auch dann korrekt, wenn eine Woche lang niemand die App öffnet.

from datetime import datetime, time

from django.utils import timezone

from .models import AemtliZuteilung
from .woche import montag as aktueller_montag, wochennummer


def planbare_personen(wg, montag):
    """Benutzer, die in der Woche ab montag Ämtli erhalten, in Beitrittsreihenfolge.

    Nur wer schon vor Wochenbeginn Mitglied war, damit niemand mitten in der Woche ein Ämtli
    erhält (E-06). Ausnahme ist die Gründungswoche: Dann war noch niemand vorher dabei, und ohne
    die Ausnahme blieben die ersten Ämtli eine Woche lang unverteilt."""
    wochenbeginn = timezone.make_aware(datetime.combine(montag, time.min))
    aktive = list(wg.mitglieder.aktive().select_related("user").order_by("beigetreten_am", "pk"))
    schon_dabei = [m.user for m in aktive if m.beigetreten_am < wochenbeginn]
    return schon_dabei or [m.user for m in aktive]


def _zuteilung(aemtli, index, personen, montag):
    person = personen[(index + wochennummer(montag)) % len(personen)]
    return AemtliZuteilung(aemtli=aemtli, user=person, woche_start=montag)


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
        [_zuteilung(a, i, personen, montag) for i, a in enumerate(aemtli)],
        ignore_conflicts=True,
    )


def neues_aemtli_einplanen(aemtli):
    """Teilt ein neu erfasstes Ämtli schon für die laufende Woche zu (US-F2-01/1)."""
    montag = aktueller_montag()
    woche_planen(aemtli.wg, montag)                       # Plant es mit, falls die Woche noch leer war
    if aemtli.zuteilungen.filter(woche_start=montag).exists():
        return
    alle = list(aemtli.wg.aemtli.aktive())
    personen = planbare_personen(aemtli.wg, montag)
    AemtliZuteilung.objects.bulk_create(
        [_zuteilung(aemtli, alle.index(aemtli), personen, montag)],
        ignore_conflicts=True,
    )
