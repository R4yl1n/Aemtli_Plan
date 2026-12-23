# Views der App "wg": WG erstellen, beitreten, verwalten, verlassen und löschen (Feature F1).

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from .forms import BeitrittForm, WGForm
from .models import Mitgliedschaft, WG, neuer_einladungscode
from .permissions import nur_wg_admin, nur_wg_mitglied


def _hat_wg(user):
    """True, wenn der Benutzer eine aktive Mitgliedschaft hat. Ausgetretene zählen nicht."""
    return Mitgliedschaft.objects.aktive().filter(user=user).exists()


@login_required
def home(request):
    """Startseite "/": mit WG zum Ämtliplan, ohne WG zu "erstellen oder beitreten"."""
    if _hat_wg(request.user):
        return redirect("aemtli_plan")                    # US-F2-02/1: das eigene Ämtli als Erstes sehen
    return redirect("wg_start")


@login_required
def wg_start(request):
    """Seite für Benutzer ohne WG: zeigt die Formulare "WG erstellen" und "Beitreten"."""
    if _hat_wg(request.user):
        return redirect("wg_detail")
    return render(request, "wg/start.html", {
        "erstellen_form": WGForm(),
        # Über den Einladungslink (?code=...) ist das Feld schon ausgefüllt, Sara muss nur noch klicken
        "beitritt_form": BeitrittForm(initial={"code": request.GET.get("code", "")}),
    })


@login_required
@require_POST
def wg_erstellen(request):
    """Legt eine neue WG an. Der Ersteller wird automatisch Admin."""
    if _hat_wg(request.user):                             # Höchstens eine aktive WG pro Benutzer
        return redirect("wg_detail")
    form = WGForm(request.POST)
    if form.is_valid():
        # WG und Admin-Mitgliedschaft gehören zusammen: entweder beide gespeichert oder keine.
        # Bei einem Doppelklick bestehen beide Requests _hat_wg(); der zweite scheitert erst am
        # UniqueConstraint. Ohne atomic() bliebe dann eine WG ohne Mitglieder zurück.
        try:
            with transaction.atomic():
                wg = form.save()
                Mitgliedschaft.objects.create(user=request.user, wg=wg, rolle=Mitgliedschaft.ADMIN)
        except IntegrityError:                            # Benutzer hat inzwischen schon eine aktive WG
            return redirect("wg_detail")
        messages.success(request, f"WG «{wg.name}» erstellt.")
        return redirect("wg_detail")
    return render(request, "wg/start.html", {             # Mit Fehlermeldungen erneut anzeigen
        "erstellen_form": form,
        "beitritt_form": BeitrittForm(),
    })


@login_required
@require_POST
def wg_beitreten(request):
    """Tritt einer bestehenden WG mit dem Einladungscode bei."""
    if _hat_wg(request.user):                             # Höchstens eine aktive WG pro Benutzer
        return redirect("wg_detail")
    form = BeitrittForm(request.POST)
    if form.is_valid():                                   # Code-Prüfung in BeitrittForm.clean
        wg = form.cleaned_data["wg"]
        # Gleicher Schutz wie bei wg_erstellen. atomic() setzt einen Savepoint, damit ein
        # IntegrityError die umgebende DB-Transaktion nicht unbrauchbar macht.
        try:
            with transaction.atomic():
                Mitgliedschaft.objects.create(user=request.user, wg=wg)
        except IntegrityError:                            # Benutzer hat inzwischen schon eine aktive WG
            return redirect("wg_detail")
        messages.success(request, f"Du bist «{wg.name}» beigetreten.")
        return redirect("wg_detail")
    return render(request, "wg/start.html", {             # Mit Fehlermeldung erneut anzeigen
        "erstellen_form": WGForm(),
        "beitritt_form": form,
    })


@nur_wg_mitglied
def wg_detail(request):
    """Übersicht der eigenen WG: Name, Einladungscode, aktive Mitglieder."""
    return render(request, "wg/detail.html", {
        "wg": request.wg,
        # Absolute Adresse, damit der Link auch in einer Chat-Nachricht funktioniert
        "einladungslink": request.build_absolute_uri(f"{reverse('wg_start')}?code={request.wg.einladungscode}"),
        "mitgliedschaften": request.wg.mitglieder.aktive().select_related("user"),  # select_related: Benutzernamen ohne Zusatzabfrage pro Zeile
        "ist_admin": request.mitgliedschaft.ist_admin,    # Nur für die Anzeige der Buttons, die Views prüfen selbst
    })


def _letzter_admin(m):
    """True, wenn m der einzige aktive Admin der WG ist. Dann darf m weder entfernt noch herabgestuft
    werden, sonst könnte niemand mehr die WG verwalten."""
    return m.ist_admin and m.wg.mitglieder.aktive().filter(rolle=Mitgliedschaft.ADMIN).count() == 1


@nur_wg_admin
def wg_umbenennen(request):
    """Admin ändert den Namen der WG, z.B. nach einem Umzug (US-F1-07)."""
    # Eigene Instanz statt request.wg: Ein ungültiger Name würde sonst schon das Objekt verändern,
    # mit dem base.html und die Fehlerseite den alten Namen anzeigen
    wg = WG.objects.get(pk=request.wg.pk)
    form = WGForm(request.POST or None, instance=wg)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"Die WG heisst jetzt «{wg.name}».")
        return redirect("wg_detail")
    return render(request, "wg/umbenennen.html", {"form": form, "wg": request.wg})


@nur_wg_admin
def mitglied_entfernen(request, pk):
    """Admin entfernt ein Mitglied aus der WG. GET zeigt eine Bestätigungsseite, POST führt es aus.
    Dabei wird auch der Einladungscode erneuert (PDF US-F1-03/3)."""
    # Filter auf die eigene WG: Fremde oder bereits ausgetretene Mitgliedschaften ergeben 404
    m = get_object_or_404(Mitgliedschaft.objects.aktive(), pk=pk, wg=request.wg)
    if _letzter_admin(m):
        messages.error(request, "Der letzte Admin kann nicht entfernt werden.")
    elif request.method != "POST":                        # GET ändert nie etwas, sondern fragt nur nach
        return render(request, "wg/entfernen.html", {"mitgliedschaft": m})
    else:
        # Die entfernte Person kennt den Code und könnte sonst sofort wieder beitreten. Beides in einer
        # Transaktion, damit nie jemand entfernt ist, während der alte Code noch gilt.
        with transaction.atomic():
            m.austreten()                                 # Austritt statt Löschen, damit die Historie erhalten bleibt
            request.wg.einladungscode = neuer_einladungscode()
            request.wg.save(update_fields=["einladungscode"])
        messages.success(request, f"{m.user.username} wurde entfernt. Der alte Einladungscode ist ungültig, "
                                  "die WG hat jetzt einen neuen.")
    return redirect("wg_detail")


@nur_wg_admin
@require_POST
def rolle_wechseln(request, pk):
    """Admin wechselt die Rolle eines Mitglieds: Mitglied <-> Admin."""
    # Filter auf die eigene WG: Fremde oder bereits ausgetretene Mitgliedschaften ergeben 404
    m = get_object_or_404(Mitgliedschaft.objects.aktive(), pk=pk, wg=request.wg)
    if _letzter_admin(m):
        messages.error(request, "Es muss mindestens ein Admin bleiben.")
    else:
        m.rolle = Mitgliedschaft.MITGLIED if m.ist_admin else Mitgliedschaft.ADMIN
        m.save()
    return redirect("wg_detail")


@nur_wg_mitglied
def wg_verlassen(request):
    """Mitglied verlässt die WG selbst. GET zeigt eine Bestätigungsseite, POST führt den Austritt aus."""
    m = request.mitgliedschaft
    allein = request.wg.mitglieder.aktive().count() == 1
    # Der einzige Admin darf nur gehen, wenn sonst niemand mehr da ist, sonst bliebe die WG unverwaltbar
    if not allein and _letzter_admin(m):
        messages.error(request, "Bitte zuerst ein anderes Mitglied zum Admin machen.")
        return redirect("wg_detail")
    if request.method != "POST":                          # GET ändert nie etwas, sondern fragt nur nach
        return render(request, "wg/verlassen.html", {
            "wg": request.wg,
            "allein": allein,                             # Hinweis, dass die WG danach keine aktiven Mitglieder mehr hat
        })
    # Auch die letzte Person tritt nur aus: Die WG bleibt ohne aktive Mitglieder bestehen, damit
    # Ämtli- und Ausgaben-Historie nicht per CASCADE verloren geht. Hart löscht nur "WG löschen".
    with transaction.atomic():
        m.austreten()
        if allein:
            # Leere WG schliessen: Mit einem alten Code soll niemand die Historie einer aufgelösten
            # WG sehen können. Den Code ersetzen statt leeren, weil das Feld unique ist.
            request.wg.einladungscode = neuer_einladungscode()
            request.wg.save(update_fields=["einladungscode"])
    messages.success(request, f"Du hast «{request.wg.name}» verlassen.")
    return redirect("wg_start")


@nur_wg_admin
def wg_loeschen(request):
    """Admin löscht die ganze WG. GET zeigt eine Bestätigungsseite, POST löscht."""
    if request.method != "POST":                          # GET ändert nie etwas, sondern fragt nur nach
        return render(request, "wg/loeschen.html", {
            "wg": request.wg,
            "anzahl": request.wg.mitglieder.aktive().count(),
        })
    name = request.wg.name                                # Merken, bevor das Objekt gelöscht ist
    # Bewusst hartes Löschen: einzige Stelle, an der Historie verschwindet. Benutzerkonten bleiben bestehen.
    # Import erst hier, weil finanzen.models selbst wg.models importiert (sonst Zirkelimport beim Start).
    from finanzen.saldo import finanzen_der_wg_loeschen
    with transaction.atomic():                            # Nie eine WG ohne Mitglieder, aber mit halben Finanzdaten zurücklassen
        finanzen_der_wg_loeschen(request.wg)
        request.wg.delete()
    messages.success(request, f"Die WG «{name}» wurde gelöscht.")
    return redirect("wg_start")


@nur_wg_admin
def code_erneuern(request):
    """Admin erzeugt einen neuen Einladungscode, z.B. wenn der alte an die falsche Person ging.
    GET zeigt eine Bestätigungsseite, POST erneuert: Wer den alten Code schon erhalten hat, kann
    danach nicht mehr beitreten, das soll nicht durch einen Fehlklick passieren."""
    if request.method != "POST":                          # GET ändert nie etwas, sondern fragt nur nach
        return render(request, "wg/code_erneuern.html", {"wg": request.wg})
    request.wg.einladungscode = neuer_einladungscode()
    request.wg.save(update_fields=["einladungscode"])
    messages.success(request, "Neuer Einladungscode erzeugt.")
    return redirect("wg_detail")
