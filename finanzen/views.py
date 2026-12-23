# Views der App "finanzen": Ausgaben und Saldo (F3) sowie die Einkaufsliste (F4).

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from wg.models import Mitgliedschaft
from wg.permissions import nur_wg_mitglied                # Zugriffsschutz aus der App "wg" wiederverwenden

from .forms import ArtikelForm, AusgabeForm, RueckzahlungForm, UmwandelnForm
from .models import Artikel, Ausgabe, Rueckzahlung
from .saldo import ausgabe_speichern, gesamtsaldo, saldi_fuer, saldo_zwischen


# ---------- F3: Ausgaben und Saldo ----------

@nur_wg_mitglied
def uebersicht(request):
    """Saldo gegenüber jedem Mitbewohner (US-F3-02) und alle Ausgaben der WG."""
    ich = request.mitgliedschaft
    ausgaben = list(Ausgabe.objects.filter(bezahlt_von__wg=request.wg)   # Nur Ausgaben der eigenen WG
                .select_related("bezahlt_von__user", "erfasst_von").prefetch_related("anteile"))
    for a in ausgaben:                                    # Meinen Anteil pro Ausgabe für die Anzeige heraussuchen
        a.mein_anteil = next((x.betrag for x in a.anteile.all() if x.schuldner_id == ich.id), None)
    return render(request, "finanzen/uebersicht.html", {
        "saldi": saldi_fuer(ich),
        "gesamt": gesamtsaldo(ich),
        "ausgaben": ausgaben,
        "rueckzahlungen": (Rueckzahlung.objects.filter(Q(von=ich) | Q(an=ich))   # Zahlungen, die mich betreffen
                           .select_related("von__user", "an__user")),
        "ich": ich,
    })


@nur_wg_mitglied
def saldo_detail(request, pk):
    """Zeigt, aus welchen Ausgaben und Rückzahlungen sich der Saldo mit einer Person zusammensetzt."""
    ich = request.mitgliedschaft
    person = get_object_or_404(Mitgliedschaft, pk=pk, wg=request.wg)
    if person == ich:
        return redirect("finanzen_uebersicht")
    posten = []                                           # Liste aller Einträge, die den Saldo beeinflussen
    for a in Ausgabe.objects.filter(bezahlt_von=ich, anteile__schuldner=person).distinct():
        posten.append({"datum": a.datum, "text": a.beschreibung, "betrag": a.anteile.get(schuldner=person).betrag,
                       "info": f"Du hast bezahlt, Anteil von {person.name}"})
    for a in Ausgabe.objects.filter(bezahlt_von=person, anteile__schuldner=ich).distinct():
        posten.append({"datum": a.datum, "text": a.beschreibung, "betrag": -a.anteile.get(schuldner=ich).betrag,
                       "info": f"{person.name} hat bezahlt, dein Anteil"})
    for r in Rueckzahlung.objects.filter(von=ich, an=person):
        posten.append({"datum": r.datum, "text": "Rückzahlung", "betrag": r.betrag, "info": f"Du an {person.name}"})
    for r in Rueckzahlung.objects.filter(von=person, an=ich):
        posten.append({"datum": r.datum, "text": "Rückzahlung", "betrag": -r.betrag, "info": f"{person.name} an dich"})
    posten.sort(key=lambda p: p["datum"], reverse=True)   # Neueste zuerst
    saldo = saldo_zwischen(ich, person)
    return render(request, "finanzen/saldo_detail.html", {
        "person": person, "posten": posten, "saldo": saldo, "saldo_abs": abs(saldo),
    })


@nur_wg_mitglied
def ausgabe_neu(request):
    """Neue Ausgabe erfassen und aufteilen (US-F3-01)."""
    form = AusgabeForm(request.POST or None, wg=request.wg, ich=request.mitgliedschaft)
    if request.method == "POST" and form.is_valid():
        ausgabe = form.save(commit=False)
        ausgabe.erfasst_von = request.mitgliedschaft      # Wer erfasst, darf später bearbeiten
        ausgabe_speichern(ausgabe, form.cleaned_data["beteiligte"])
        messages.success(request, f"Ausgabe «{ausgabe.beschreibung}» erfasst.")
        return redirect("finanzen_uebersicht")
    return render(request, "finanzen/ausgabe_form.html", {"form": form, "titel": "Ausgabe erfassen"})


def _eigene_ausgabe(request, pk):
    """Holt eine Ausgabe der eigenen WG, die ich selbst erfasst habe. Sonst 404 bzw. 403."""
    ausgabe = get_object_or_404(Ausgabe, pk=pk, bezahlt_von__wg=request.wg)
    if ausgabe.erfasst_von_id != request.mitgliedschaft.id:
        raise PermissionDenied                            # Nur eigene Ausgaben bearbeiten/löschen
    return ausgabe


@nur_wg_mitglied
def ausgabe_bearbeiten(request, pk):
    """Selbst erfasste Ausgabe bearbeiten. Die Anteile werden neu berechnet."""
    ausgabe = _eigene_ausgabe(request, pk)
    form = AusgabeForm(request.POST or None, instance=ausgabe, wg=request.wg, ich=request.mitgliedschaft)
    if request.method == "POST" and form.is_valid():
        ausgabe_speichern(form.save(commit=False), form.cleaned_data["beteiligte"])
        messages.success(request, "Ausgabe gespeichert.")
        return redirect("finanzen_uebersicht")
    return render(request, "finanzen/ausgabe_form.html", {"form": form, "titel": "Ausgabe bearbeiten", "ausgabe": ausgabe})


@nur_wg_mitglied
@require_POST
def ausgabe_loeschen(request, pk):
    """Selbst erfasste Ausgabe löschen. Anteile werden mitgelöscht, umgewandelte Artikel wieder freigegeben."""
    ausgabe = _eigene_ausgabe(request, pk)
    ausgabe.delete()
    messages.success(request, "Ausgabe gelöscht.")
    return redirect("finanzen_uebersicht")


@nur_wg_mitglied
def rueckzahlung_neu(request):
    """Zahlung an einen Mitbewohner erfassen (US-F3-03)."""
    form = RueckzahlungForm(request.POST or None, ich=request.mitgliedschaft)
    if request.method == "POST" and form.is_valid():
        zahlung = form.save(commit=False)
        zahlung.von = request.mitgliedschaft              # Man kann nur eigene Zahlungen erfassen
        zahlung.save()
        messages.success(request, f"Zahlung an {zahlung.an.name} erfasst.")
        return redirect("finanzen_uebersicht")
    return render(request, "finanzen/rueckzahlung_form.html", {"form": form})


@nur_wg_mitglied
@require_POST
def rueckzahlung_loeschen(request, pk):
    """Irrtümlich erfasste Zahlung löschen, z.B. bei einem Tippfehler im Betrag (PDF US-F3-03/4).
    Der Saldo stimmt danach von selbst wieder, weil er nie gespeichert wird."""
    zahlung = get_object_or_404(Rueckzahlung, pk=pk, von__wg=request.wg)  # Fremde WG ergibt 404
    # "von" ist immer die Person, die erfasst hat. Wer das Geld erhalten hat, darf nicht löschen,
    # sonst könnte sie eine beglichene Schuld wieder aufleben lassen.
    if zahlung.von_id != request.mitgliedschaft.id:
        raise PermissionDenied
    zahlung.delete()
    messages.success(request, "Zahlung gelöscht.")
    return redirect("finanzen_uebersicht")


# ---------- F4: Einkaufsliste ----------

@nur_wg_mitglied
def einkaufsliste(request):
    """Gemeinsame Einkaufsliste: Artikel hinzufügen und anzeigen (US-F4-01, US-F4-02)."""
    if request.method == "POST":
        form = ArtikelForm(request.POST)
        if form.is_valid():
            artikel = form.save(commit=False)
            artikel.wg = request.wg
            artikel.save()
            return redirect("einkaufsliste")
    else:
        form = ArtikelForm()
    liste = Artikel.objects.filter(wg=request.wg, ausgabe__isnull=True).select_related("gekauft_von__user")  # Umgewandelte ausblenden
    return render(request, "finanzen/einkaufsliste.html", {
        "form": form,
        "offen": [a for a in liste if not a.ist_gekauft],
        "gekauft": [a for a in liste if a.ist_gekauft],
    })


@nur_wg_mitglied
@require_POST
def artikel_abhaken(request, pk):
    """Artikel als gekauft abhaken oder das Abhaken rückgängig machen."""
    artikel = get_object_or_404(Artikel, pk=pk, wg=request.wg, ausgabe__isnull=True)
    if artikel.ist_gekauft:
        artikel.gekauft_am, artikel.gekauft_von = None, None          # Rückgängig
    else:
        artikel.gekauft_am, artikel.gekauft_von = timezone.now(), request.mitgliedschaft
    artikel.save()
    return redirect("einkaufsliste")


@nur_wg_mitglied
def artikel_bearbeiten(request, pk):
    """Bezeichnung und Menge eines Artikels ändern (PDF US-F4-01/3)."""
    # Umgewandelte Artikel sind gesperrt: Ihr Name steht schon in der Beschreibung der Ausgabe
    artikel = get_object_or_404(Artikel, pk=pk, wg=request.wg, ausgabe__isnull=True)
    form = ArtikelForm(request.POST or None, instance=artikel)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"«{artikel.bezeichnung}» gespeichert.")
        return redirect("einkaufsliste")
    return render(request, "finanzen/artikel_bearbeiten.html", {"form": form, "artikel": artikel})


@nur_wg_mitglied
@require_POST
def artikel_loeschen(request, pk):
    """Artikel von der Liste löschen."""
    get_object_or_404(Artikel, pk=pk, wg=request.wg, ausgabe__isnull=True).delete()
    return redirect("einkaufsliste")


@nur_wg_mitglied
def umwandeln(request):
    """Abgehakte Artikel in eine gemeinsame Ausgabe umwandeln (US-F4-03)."""
    form = UmwandelnForm(request.POST or None, wg=request.wg, ich=request.mitgliedschaft)
    if request.method == "POST" and form.is_valid():
        artikel = list(form.cleaned_data["artikel"])
        with transaction.atomic():                        # Ausgabe erstellen und Artikel verknüpfen: alles oder nichts
            ausgabe = Ausgabe(
                beschreibung="Einkauf: " + ", ".join(a.bezeichnung for a in artikel),
                betrag=form.cleaned_data["betrag"],
                datum=timezone.localdate(),
                bezahlt_von=form.cleaned_data["bezahlt_von"],
                erfasst_von=request.mitgliedschaft,
            )
            ausgabe.beschreibung = ausgabe.beschreibung[:200]  # Feld ist max. 200 Zeichen lang
            ausgabe_speichern(ausgabe, form.cleaned_data["beteiligte"])
            Artikel.objects.filter(pk__in=[a.pk for a in artikel]).update(ausgabe=ausgabe)
        messages.success(request, "Einkauf als Ausgabe erfasst.")
        return redirect("finanzen_uebersicht")
    return render(request, "finanzen/umwandeln.html", {"form": form})
