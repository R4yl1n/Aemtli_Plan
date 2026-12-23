# Views der App "aemtli": Ämtliplan, Abhaken, Ämtli verwalten und Verlauf (Feature F2).

from collections import defaultdict
from datetime import timedelta

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from wg.permissions import nur_wg_admin, nur_wg_mitglied

from .forms import AemtliForm, UmteilenForm
from .models import Aemtli, AemtliZuteilung
from .rotation import neues_aemtli_einplanen, vorschau, woche_planen
from .woche import montag, sonntag

VERLAUF_WOCHEN = 4                                        # US-F2-05/1


def _plan_der_woche(wg, montag_, mit_entfallenen=False):
    """Zuteilungen, die im Plan einer Woche erscheinen: ohne gelöschte Ämtli und normalerweise
    ohne entfallene. Admins sehen die entfallenen, damit sie sie jemand anderem geben können."""
    zuteilungen = (AemtliZuteilung.objects
                   .filter(aemtli__wg=wg, woche_start=montag_, aemtli__geloescht_am__isnull=True)
                   .select_related("aemtli", "user")
                   .order_by("aemtli"))
    return zuteilungen if mit_entfallenen else zuteilungen.filter(entfallen=False)


@nur_wg_mitglied
def plan(request):
    """Ämtliplan der laufenden Woche, mit den eigenen Ämtli zuoberst (US-F2-02)."""
    m = montag()
    woche_planen(request.wg, m)                           # Ersetzt einen Hintergrund-Job, siehe rotation.py
    ist_admin = request.mitgliedschaft.ist_admin
    zuteilungen = list(_plan_der_woche(request.wg, m, mit_entfallenen=ist_admin))
    return render(request, "aemtli/plan.html", {
        "montag": m,
        "sonntag": sonntag(m),
        "zuteilungen": zuteilungen,
        "meine": [z for z in zuteilungen if z.user_id == request.user.pk and not z.entfallen],
        # Damit man z.B. Ferien planen oder tauschen kann, bevor die Woche beginnt
        "meine_naechste": [a for a, user in vorschau(request.wg, m + timedelta(weeks=1)) if user.pk == request.user.pk],
        "ist_admin": ist_admin,
        # Auswahl fürs Umteilen, nur für Admins nötig
        "personen": UmteilenForm(wg=request.wg).fields["person"].queryset.order_by("username") if ist_admin else [],
    })


@nur_wg_admin
@require_POST
def umteilen(request, pk):
    """Admin gibt eine Zuteilung der laufenden Woche einer anderen Person, z.B. bei Ferien (US-F2-06).
    Die Rotation der nächsten Wochen ändert sich dadurch nicht, weil sie nur von der Wochennummer abhängt."""
    z = get_object_or_404(AemtliZuteilung, pk=pk, aemtli__wg=request.wg)  # Fremde WG ergibt 404
    # Erledigtes bleibt bei der Person, die es gemacht hat, sonst stimmt der Verlauf nicht mehr
    if z.woche_start != montag() or z.erledigt or z.aemtli.geloescht_am:
        messages.error(request, "Dieses Ämtli kann nicht mehr umgeteilt werden.")
        return redirect("aemtli_plan")
    form = UmteilenForm(request.POST, wg=request.wg)
    if not form.is_valid():
        messages.error(request, "Bitte ein Mitglied der WG auswählen.")
        return redirect("aemtli_plan")
    z.user = form.cleaned_data["person"]
    z.entfallen = False                                   # Ein entfallenes Ämtli wird so wieder vergeben
    z.save(update_fields=["user", "entfallen"])
    messages.success(request, f"«{z.aemtli.bezeichnung}» ist diese Woche bei {z.user.username}.")
    return redirect("aemtli_plan")


@nur_wg_mitglied
@require_POST
def status_setzen(request, pk):
    """Eigenes Ämtli abhaken oder das Abhaken rückgängig machen (US-F2-03).

    Der Zielzustand kommt als Feld "erledigt" mit, statt den Status umzuschalten: Ein Doppelklick
    würde ein Umschalten sofort wieder aufheben."""
    z = get_object_or_404(AemtliZuteilung, pk=pk, aemtli__wg=request.wg)  # Fremde WG ergibt 404
    if z.user_id != request.user.pk:
        raise PermissionDenied
    if z.woche_start != montag() or z.entfallen or z.aemtli.geloescht_am:
        messages.error(request, "Dieses Ämtli kann nicht mehr geändert werden.")
        return redirect("aemtli_plan")
    if request.POST.get("erledigt") == "1":
        z.erledigt_am = z.erledigt_am or timezone.now()  # Erneutes Abhaken behält den ersten Zeitpunkt
    else:
        z.erledigt_am = None
    z.save(update_fields=["erledigt_am"])
    return redirect("aemtli_plan")


@nur_wg_admin
def verwalten(request):
    """Liste der Ämtli mit Formular zum Erfassen (US-F2-01). Normale Mitglieder erhalten 403."""
    form = AemtliForm(request.POST or None, wg=request.wg)
    if request.method == "POST" and form.is_valid():
        aemtli = form.save(commit=False)
        aemtli.wg = request.wg
        with transaction.atomic():                       # Ämtli ohne Zuteilung der laufenden Woche wäre ein halber Zustand
            aemtli.save()
            neues_aemtli_einplanen(aemtli)
        messages.success(request, f"Ämtli «{aemtli.bezeichnung}» erfasst.")
        return redirect("aemtli_verwalten")
    return render(request, "aemtli/verwalten.html", {
        "form": form,
        "aemtli_liste": request.wg.aemtli.aktive(),
    })


@nur_wg_admin
def bearbeiten(request, pk):
    """Ämtli umbenennen oder die Beschreibung ändern. Gilt auch rückwirkend im Verlauf (US-F2-01/4)."""
    aemtli = get_object_or_404(Aemtli.objects.aktive(), pk=pk, wg=request.wg)
    form = AemtliForm(request.POST or None, instance=aemtli, wg=request.wg)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            form.save()
            neues_aemtli_einplanen(aemtli)                # Neues Intervall kann das Ämtli schon diese Woche fällig machen
        messages.success(request, "Ämtli gespeichert.")
        return redirect("aemtli_verwalten")
    return render(request, "aemtli/bearbeiten.html", {"form": form, "aemtli": aemtli})


@nur_wg_admin
def loeschen(request, pk):
    """Ämtli löschen. GET zeigt eine Bestätigungsseite, POST löscht (US-F2-01/5)."""
    aemtli = get_object_or_404(Aemtli.objects.aktive(), pk=pk, wg=request.wg)
    if request.method != "POST":
        return render(request, "aemtli/loeschen.html", {"aemtli": aemtli})
    with transaction.atomic():
        aemtli.geloescht_am = timezone.now()
        aemtli.save(update_fields=["geloescht_am"])
        # Eine offene Zuteilung der laufenden Woche soll im Verlauf nicht als "nicht erledigt" zählen
        aemtli.zuteilungen.filter(woche_start__gte=montag(), erledigt_am__isnull=True).update(entfallen=True)
    messages.success(request, f"Ämtli «{aemtli.bezeichnung}» gelöscht.")
    return redirect("aemtli_verwalten")


@nur_wg_mitglied
def verlauf(request):
    """Wer in den letzten Wochen was erledigt hat, pro Woche und pro Person (US-F2-05).
    Die laufende Woche zählt mit, damit der Verlauf schon in der ersten Woche etwas zeigt."""
    m = montag()
    woche_planen(request.wg, m)
    erste = m - timedelta(weeks=VERLAUF_WOCHEN - 1)
    zuteilungen = (AemtliZuteilung.objects
                   .filter(aemtli__wg=request.wg, woche_start__gte=erste)
                   .select_related("aemtli", "user"))

    # Nur Wochen mit Zuteilungen: Eine junge WG hat noch keine 4 Wochen (US-F2-05/3)
    wochen = defaultdict(list)
    pro_person = defaultdict(lambda: {"zugeteilt": 0, "erledigt": 0})
    for z in zuteilungen:
        wochen[z.woche_start].append(z)
        if not z.entfallen:                               # Entfallene Ämtli waren nicht mehr zu erledigen
            pro_person[z.user.username]["zugeteilt"] += 1
            pro_person[z.user.username]["erledigt"] += z.erledigt

    return render(request, "aemtli/verlauf.html", {
        "wochen": [
            {"montag": w, "sonntag": sonntag(w), "laufend": w == m, "zuteilungen": wochen[w]}
            for w in sorted(wochen, reverse=True)
        ],
        "pro_person": sorted(pro_person.items()),
    })
