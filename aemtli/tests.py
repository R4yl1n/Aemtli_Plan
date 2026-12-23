# Automatische Tests für Feature F2 (Ämtliplan mit Rotation und Abhaken).
# Die Kürzel in den Docstrings verweisen auf die Akzeptanzkriterien, z.B. US-F2-04/3 = Story US-F2-04, Kriterium 3.

from datetime import date, timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from wg.models import Mitgliedschaft, WG

from .models import Aemtli, AemtliZuteilung
from .rotation import ist_faellig, vorschau, woche_planen
from .woche import montag, wochennummer

User = get_user_model()

DIESE_WOCHE = montag()
LETZTE_WOCHE = DIESE_WOCHE - timedelta(weeks=1)
NAECHSTE_WOCHE = DIESE_WOCHE + timedelta(weeks=1)


def make_user(name):
    return User.objects.create_user(name, password="pw12345!x")


def heute_ist(datum):
    """Verschiebt "heute" für die Dauer eines with-Blocks, um einen Wochenwechsel zu simulieren."""
    return mock.patch("aemtli.woche.timezone.localdate", return_value=datum)


class F2Basis(TestCase):
    """WG mit Lena (Admin), Marco und Sara, alle schon vor dieser Woche beigetreten."""

    def setUp(self):
        self.wg = WG.objects.create(name="WG")
        self.lena, self.marco, self.sara = make_user("lena"), make_user("marco"), make_user("sara")
        Mitgliedschaft.objects.create(user=self.lena, wg=self.wg, rolle=Mitgliedschaft.ADMIN)
        Mitgliedschaft.objects.create(user=self.marco, wg=self.wg)
        Mitgliedschaft.objects.create(user=self.sara, wg=self.wg)
        # Beitritt vor der laufenden Woche, sonst gälte die Ausnahme für die Gründungswoche
        Mitgliedschaft.objects.update(beigetreten_am=timezone.now() - timedelta(weeks=2))

    def aemtli(self, *namen):
        return [Aemtli.objects.create(wg=self.wg, bezeichnung=n) for n in namen]

    def plan(self, woche):
        """{Ämtli-Name: Benutzername} für eine Woche."""
        return {z.aemtli.bezeichnung: z.user.username
                for z in AemtliZuteilung.objects.filter(woche_start=woche).select_related("aemtli", "user")}


class AemtliVerwaltenTests(F2Basis):
    """US-F2-01: Admins erfassen, ändern und löschen Ämtli."""

    def setUp(self):
        super().setUp()
        self.client.force_login(self.lena)

    def test_erfasstes_aemtli_erscheint_ab_laufender_woche(self):
        """US-F2-01/1"""
        r = self.client.post(reverse("aemtli_verwalten"), {"bezeichnung": "Bad"})
        self.assertRedirects(r, reverse("aemtli_verwalten"))
        self.assertContains(self.client.get(reverse("aemtli_plan")), "Bad")
        self.assertTrue(AemtliZuteilung.objects.filter(aemtli__bezeichnung="Bad", woche_start=DIESE_WOCHE).exists())

    def test_neues_aemtli_in_bereits_geplanter_woche(self):
        """US-F2-01/1: Auch wenn die Woche schon geplant ist, erhält ein neues Ämtli sofort eine Person."""
        self.aemtli("Bad")
        woche_planen(self.wg)
        self.client.post(reverse("aemtli_verwalten"), {"bezeichnung": "Küche"})
        self.assertIn("Küche", self.plan(DIESE_WOCHE))

    def test_leerer_name_wird_abgelehnt(self):
        """US-F2-01/2"""
        r = self.client.post(reverse("aemtli_verwalten"), {"bezeichnung": "  "})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "is-invalid")
        self.assertFalse(Aemtli.objects.exists())

    def test_doppelter_name_wird_abgelehnt(self):
        """US-F2-01/3: auch bei anderer Gross-/Kleinschreibung."""
        self.aemtli("Bad")
        r = self.client.post(reverse("aemtli_verwalten"), {"bezeichnung": "bad"})
        self.assertContains(r, "schon ein Ämtli mit diesem Namen")
        self.assertEqual(Aemtli.objects.count(), 1)

    def test_gleicher_name_in_anderer_wg_erlaubt(self):
        """US-F2-01/3 gilt nur innerhalb der eigenen WG."""
        Aemtli.objects.create(wg=WG.objects.create(name="Andere"), bezeichnung="Bad")
        self.client.post(reverse("aemtli_verwalten"), {"bezeichnung": "Bad"})
        self.assertTrue(self.wg.aemtli.filter(bezeichnung="Bad").exists())

    def test_umbenennen(self):
        """US-F2-01/4: Der neue Name erscheint bei allen, auch im Plan von Marco."""
        (bad,) = self.aemtli("Bad")
        r = self.client.post(reverse("aemtli_bearbeiten", args=[bad.pk]), {"bezeichnung": "Badezimmer"})
        self.assertRedirects(r, reverse("aemtli_verwalten"))
        self.client.force_login(self.marco)
        self.assertContains(self.client.get(reverse("aemtli_plan")), "Badezimmer")

    def test_umbenennen_ohne_aenderung_ist_kein_duplikat(self):
        """Den eigenen Namen beim Speichern nicht als doppelt werten."""
        (bad,) = self.aemtli("Bad")
        r = self.client.post(reverse("aemtli_bearbeiten", args=[bad.pk]), {"bezeichnung": "Bad", "beschreibung": "neu"})
        self.assertRedirects(r, reverse("aemtli_verwalten"))

    def test_loeschen_entfernt_aus_plan(self):
        """US-F2-01/5: weg aus der laufenden und den kommenden Wochen."""
        bad, kueche = self.aemtli("Bad", "Küche")
        woche_planen(self.wg)
        r = self.client.post(reverse("aemtli_loeschen", args=[bad.pk]))
        self.assertRedirects(r, reverse("aemtli_verwalten"))
        self.assertNotContains(self.client.get(reverse("aemtli_plan")), "Bad")
        woche_planen(self.wg, NAECHSTE_WOCHE)
        self.assertNotIn("Bad", self.plan(NAECHSTE_WOCHE))

    def test_loeschen_braucht_bestaetigung(self):
        """GET zeigt nur die Bestätigungsseite."""
        (bad,) = self.aemtli("Bad")
        self.assertEqual(self.client.get(reverse("aemtli_loeschen", args=[bad.pk])).status_code, 200)
        bad.refresh_from_db()
        self.assertIsNone(bad.geloescht_am)

    def test_geloeschter_name_wieder_verwendbar(self):
        """Nach dem Löschen darf ein neues Ämtli denselben Namen tragen."""
        (bad,) = self.aemtli("Bad")
        self.client.post(reverse("aemtli_loeschen", args=[bad.pk]))
        self.client.post(reverse("aemtli_verwalten"), {"bezeichnung": "Bad"})
        self.assertEqual(self.wg.aemtli.aktive().filter(bezeichnung="Bad").count(), 1)

    def test_mitglied_darf_nicht_verwalten(self):
        """US-F2-01/6: Erfassen, Ändern und Löschen werden einem normalen Mitglied verweigert."""
        (bad,) = self.aemtli("Bad")
        self.client.force_login(self.marco)
        self.assertEqual(self.client.post(reverse("aemtli_verwalten"), {"bezeichnung": "X"}).status_code, 403)
        self.assertEqual(self.client.post(reverse("aemtli_bearbeiten", args=[bad.pk]), {"bezeichnung": "X"}).status_code, 403)
        self.assertEqual(self.client.post(reverse("aemtli_loeschen", args=[bad.pk])).status_code, 403)
        bad.refresh_from_db()
        self.assertEqual(bad.bezeichnung, "Bad")
        self.assertIsNone(bad.geloescht_am)
        self.assertEqual(Aemtli.objects.count(), 1)

    def test_fremdes_aemtli_nicht_verwaltbar(self):
        """Ein Admin kann Ämtli einer anderen WG weder ändern noch löschen."""
        fremd = Aemtli.objects.create(wg=WG.objects.create(name="Andere"), bezeichnung="Bad")
        self.assertEqual(self.client.post(reverse("aemtli_bearbeiten", args=[fremd.pk]), {"bezeichnung": "X"}).status_code, 404)
        self.assertEqual(self.client.post(reverse("aemtli_loeschen", args=[fremd.pk])).status_code, 404)


class PlanAnzeigeTests(F2Basis):
    """US-F2-02: Mein Ämtli der Woche sehen."""

    def test_startseite_fuehrt_zum_plan(self):
        """US-F2-02/1: Nach dem Login sieht man als Erstes den Ämtliplan."""
        self.client.force_login(self.marco)
        self.assertRedirects(self.client.get(reverse("home")), reverse("aemtli_plan"))

    def test_eigene_aemtli_zuoberst(self):
        """US-F2-02/1: Die eigenen Ämtli stehen unter "Meine Ämtli"."""
        self.aemtli("Bad", "Küche", "Abfall")
        self.client.force_login(self.marco)
        r = self.client.get(reverse("aemtli_plan"))
        marcos = [z.aemtli.bezeichnung for z in r.context["meine"]]
        self.assertEqual(marcos, [a for a, p in self.plan(DIESE_WOCHE).items() if p == "marco"])
        self.assertEqual(len(marcos), 1)

    def test_frei_hinweis(self):
        """US-F2-02/2: Ohne Ämtli steht der Hinweis, dass man frei hat."""
        self.aemtli("Bad")
        woche_planen(self.wg)
        frei = next(u for u in (self.lena, self.marco, self.sara) if u.username != self.plan(DIESE_WOCHE)["Bad"])
        self.client.force_login(frei)
        self.assertContains(self.client.get(reverse("aemtli_plan")), "Du hast diese Woche frei.")

    def test_plan_zeigt_alle_mit_person_status_und_daten(self):
        """US-F2-02/3, /4, /5: alle Ämtli mit Person, Status als Text und Datum der Woche."""
        self.aemtli("Bad", "Küche")
        woche_planen(self.wg)
        AemtliZuteilung.objects.filter(aemtli__bezeichnung="Bad").update(erledigt_am=timezone.now())
        self.client.force_login(self.sara)
        r = self.client.get(reverse("aemtli_plan"))
        for ämtli, person in self.plan(DIESE_WOCHE).items():
            self.assertContains(r, ämtli)
            self.assertContains(r, person)
        self.assertContains(r, "✓ erledigt")
        self.assertContains(r, "○ offen")
        self.assertContains(r, DIESE_WOCHE.strftime("%d.%m."))
        self.assertContains(r, (DIESE_WOCHE + timedelta(days=6)).strftime("%d.%m.%Y"))

    def test_fremde_wg_unsichtbar(self):
        """Der Plan zeigt nur Ämtli der eigenen WG."""
        Aemtli.objects.create(wg=WG.objects.create(name="Andere"), bezeichnung="Geheim")
        self.client.force_login(self.marco)
        self.assertNotContains(self.client.get(reverse("aemtli_plan")), "Geheim")

    def test_login_noetig(self):
        """Ohne Login führt der Plan zur Anmeldung."""
        r = self.client.get(reverse("aemtli_plan"))
        self.assertIn(reverse("login"), r.url)


class AbhakenTests(F2Basis):
    """US-F2-03: Ämtli abhaken."""

    def setUp(self):
        super().setUp()
        self.aemtli("Bad")
        woche_planen(self.wg)
        self.z = AemtliZuteilung.objects.get(woche_start=DIESE_WOCHE)
        self.zustaendig = self.z.user
        self.andere = next(u for u in (self.lena, self.marco, self.sara) if u != self.zustaendig)

    def setze(self, erledigt, z=None):
        z = z or self.z
        return self.client.post(reverse("aemtli_status", args=[z.pk]), {"erledigt": erledigt})

    def test_abhaken_sehen_alle(self):
        """US-F2-03/1: Nach dem Abhaken sehen auch die anderen den Status und die Person."""
        self.client.force_login(self.zustaendig)
        self.assertRedirects(self.setze("1"), reverse("aemtli_plan"))
        self.z.refresh_from_db()
        self.assertTrue(self.z.erledigt)
        self.client.force_login(self.andere)
        r = self.client.get(reverse("aemtli_plan"))
        self.assertContains(r, "✓ erledigt")
        self.assertContains(r, self.zustaendig.username)

    def test_andere_sehen_datum_der_erledigung(self):
        """PDF US-F2-05/2: Im Plan steht bei erledigten Ämtli das Datum, auch für die anderen Mitglieder."""
        self.client.force_login(self.zustaendig)
        self.setze("1")
        self.z.refresh_from_db()
        # Ortszeit wie in der Vorlage: Kurz nach Mitternacht wäre das UTC-Datum noch der Vortag
        datum = timezone.localtime(self.z.erledigt_am).strftime("%d.%m.%Y")
        self.client.force_login(self.andere)
        self.assertContains(self.client.get(reverse("aemtli_plan")), f"✓ erledigt am {datum}")

    def test_rueckgaengig(self):
        """US-F2-03/2"""
        self.client.force_login(self.zustaendig)
        self.setze("1")
        self.setze("0")
        self.z.refresh_from_db()
        self.assertFalse(self.z.erledigt)

    def test_doppelklick_bleibt_erledigt(self):
        """Zweimal "Erledigt" schaltet nicht wieder zurück."""
        self.client.force_login(self.zustaendig)
        self.setze("1")
        self.setze("1")
        self.z.refresh_from_db()
        self.assertTrue(self.z.erledigt)

    def test_fremdes_aemtli_nicht_abhakbar(self):
        """US-F2-03/3"""
        self.client.force_login(self.andere)
        self.assertEqual(self.setze("1").status_code, 403)
        self.z.refresh_from_db()
        self.assertFalse(self.z.erledigt)

    def test_andere_wg_nicht_abhakbar(self):
        """Eine Zuteilung einer fremden WG ergibt 404, selbst für Admins."""
        fremd = Aemtli.objects.create(wg=WG.objects.create(name="Andere"), bezeichnung="X")
        z = AemtliZuteilung.objects.create(aemtli=fremd, user=self.lena, woche_start=DIESE_WOCHE)
        self.client.force_login(self.lena)
        self.assertEqual(self.setze("1", z).status_code, 404)

    def test_vergangene_woche_gesperrt(self):
        """US-F2-03/4: Eine vergangene Woche lässt sich weder abhaken noch zurücksetzen."""
        alt = AemtliZuteilung.objects.create(aemtli=self.z.aemtli, user=self.zustaendig, woche_start=LETZTE_WOCHE)
        self.client.force_login(self.zustaendig)
        self.setze("1", alt)
        alt.refresh_from_db()
        self.assertFalse(alt.erledigt)

    def test_nach_wochenwechsel_gesperrt(self):
        """US-F2-03/4: Was letzte Woche erledigt wurde, bleibt nach dem Montag erledigt."""
        self.client.force_login(self.zustaendig)
        self.setze("1")
        with heute_ist(NAECHSTE_WOCHE):
            self.setze("0")
        self.z.refresh_from_db()
        self.assertTrue(self.z.erledigt)


class RotationTests(F2Basis):
    """US-F2-04: Automatische Wochenrotation."""

    def test_neue_woche_ohne_zutun_zugeteilt(self):
        """US-F2-04/1: Wer am Montag den Plan öffnet, sieht schon alle Ämtli zugeteilt."""
        self.aemtli("Bad", "Küche")
        self.client.force_login(self.marco)
        with heute_ist(NAECHSTE_WOCHE):
            self.client.get(reverse("aemtli_plan"))
        self.assertEqual(set(self.plan(NAECHSTE_WOCHE)), {"Bad", "Küche"})

    def test_naechste_person_in_beitrittsreihenfolge(self):
        """US-F2-04/2: Jedes Ämtli geht jede Woche an die nächste Person (lena -> marco -> sara -> lena)."""
        self.aemtli("Bad", "Küche")
        reihe = ["lena", "marco", "sara"]
        for k in range(4):
            woche = DIESE_WOCHE + timedelta(weeks=k)
            woche_planen(self.wg, woche)
            vorher = self.plan(woche - timedelta(weeks=1))
            for ämtli, person in self.plan(woche).items():
                if ämtli in vorher:
                    self.assertEqual(person, reihe[(reihe.index(vorher[ämtli]) + 1) % 3])

    def test_gleich_viele_aemtli_wie_personen_ist_fair(self):
        """US-F2-04/3: Pro Woche hat jede Person genau ein Ämtli, nach 3 Wochen jede jedes einmal."""
        self.aemtli("Bad", "Küche", "Abfall")
        gemacht = {"lena": set(), "marco": set(), "sara": set()}
        for k in range(3):
            woche = DIESE_WOCHE + timedelta(weeks=k)
            woche_planen(self.wg, woche)
            plan = self.plan(woche)
            self.assertEqual(sorted(plan.values()), ["lena", "marco", "sara"])
            for ämtli, person in plan.items():
                gemacht[person].add(ämtli)
        self.assertTrue(all(s == {"Bad", "Küche", "Abfall"} for s in gemacht.values()))

    def test_mehr_aemtli_als_personen(self):
        """US-F2-04/4: Bei 4 Ämtli und 3 Personen hat genau eine Person zwei Ämtli."""
        self.aemtli("A", "B", "C", "D")
        woche_planen(self.wg)
        anzahl = sorted(list(self.plan(DIESE_WOCHE).values()).count(p) for p in ("lena", "marco", "sara"))
        self.assertEqual(anzahl, [1, 1, 2])

    def test_weniger_aemtli_als_personen(self):
        """US-F2-04/4: Bei 1 Ämtli und 3 Personen haben zwei Personen frei."""
        self.aemtli("Bad")
        woche_planen(self.wg)
        self.assertEqual(len(self.plan(DIESE_WOCHE)), 1)

    def test_neues_mitglied_erst_ab_naechster_woche(self):
        """US-F2-04/5: Wer diese Woche beitritt, erhält erst ab nächster Woche Ämtli."""
        self.aemtli("A", "B", "C")
        woche_planen(self.wg)
        tom = make_user("tom")
        Mitgliedschaft.objects.create(user=tom, wg=self.wg)
        self.aemtli("D")
        self.client.force_login(self.lena)
        self.client.post(reverse("aemtli_verwalten"), {"bezeichnung": "E"})
        self.assertNotIn("tom", self.plan(DIESE_WOCHE).values())
        woche_planen(self.wg, NAECHSTE_WOCHE)
        self.assertIn("tom", self.plan(NAECHSTE_WOCHE).values())

    def test_austritt_offene_aemtli_entfallen(self):
        """US-F2-04/6: Offene Ämtli der austretenden Person verschwinden aus dem Plan und
        werden nicht an jemand anderen weitergegeben. Ab nächster Woche ist sie nicht mehr dabei."""
        self.aemtli("Bad", "Küche", "Abfall")
        woche_planen(self.wg)
        marcos = [a for a, p in self.plan(DIESE_WOCHE).items() if p == "marco"]
        self.client.force_login(self.marco)
        self.client.post(reverse("wg_verlassen"))
        self.client.force_login(self.sara)                # Normales Mitglied: Admins sehen Entfallenes zum Umteilen
        r = self.client.get(reverse("aemtli_plan"))
        # Nur die laufende Woche prüfen: Unter "Nächste Woche für dich" darf der Name zu Recht stehen
        angezeigt = [z.aemtli.bezeichnung for z in r.context["zuteilungen"]]
        for ämtli in marcos:
            self.assertNotIn(ämtli, angezeigt)
        self.assertEqual(self.plan(DIESE_WOCHE)[marcos[0]], "marco")
        woche_planen(self.wg, NAECHSTE_WOCHE)
        self.assertNotIn("marco", self.plan(NAECHSTE_WOCHE).values())
        self.assertEqual(len(self.plan(NAECHSTE_WOCHE)), 3)

    def test_admin_sieht_ausgetretene_nicht_mehr_als_zustaendig(self):
        """Admins sehen Entfallenes zum Umteilen, aber ohne die ausgetretene Person. Auch nach
        einem Wiedereintritt darf sie nicht als zuständig erscheinen oder vorausgewählt sein."""
        self.aemtli("Bad", "Küche", "Abfall")
        woche_planen(self.wg)
        z = AemtliZuteilung.objects.get(user=self.marco, woche_start=DIESE_WOCHE)
        Mitgliedschaft.objects.get(user=self.marco).austreten()
        Mitgliedschaft.objects.create(user=self.marco, wg=self.wg)   # Wiedereintritt in derselben Woche
        self.client.force_login(self.lena)
        r = self.client.get(reverse("aemtli_plan"))
        zeile = r.content.decode().split(f'id="person-{z.pk}"')[0].rsplit("<li", 1)[1]
        self.assertIn("niemand", zeile)
        self.assertNotIn("marco", zeile)
        self.assertNotContains(r, f'<option value="{self.marco.pk}" selected>')
        self.assertNotIn(z, r.context["meine"])

    def test_austritt_erledigtes_bleibt(self):
        """Was die Person vor dem Austritt erledigt hat, bleibt erledigt und zählt im Verlauf."""
        self.aemtli("Bad")
        woche_planen(self.wg)
        z = AemtliZuteilung.objects.get()
        z.erledigt_am = timezone.now()
        z.save()
        Mitgliedschaft.objects.get(user=z.user).austreten()
        z.refresh_from_db()
        self.assertFalse(z.entfallen)

    def test_entfernen_durch_admin_wirkt_gleich(self):
        """US-F2-04/6 gilt auch, wenn ein Admin jemanden entfernt."""
        self.aemtli("Bad", "Küche", "Abfall")
        woche_planen(self.wg)
        self.client.force_login(self.lena)
        m = Mitgliedschaft.objects.get(user=self.sara)
        self.client.post(reverse("mitglied_entfernen", args=[m.pk]))
        self.assertTrue(AemtliZuteilung.objects.get(user=self.sara).entfallen)

    def test_unerledigtes_rotiert_normal_weiter(self):
        """US-F2-04/7: Ein nicht erledigtes Ämtli wird nicht nachgeholt, sondern geht normal weiter."""
        self.aemtli("Bad", "Küche", "Abfall")
        woche_planen(self.wg)
        woche_planen(self.wg, NAECHSTE_WOCHE)
        vorher, nachher = self.plan(DIESE_WOCHE), self.plan(NAECHSTE_WOCHE)
        self.assertTrue(all(vorher[a] != nachher[a] for a in vorher))

    def test_geplante_woche_wird_nicht_neu_verteilt(self):
        """Ein neues Ämtli oder ein Beitritt verschiebt die bestehenden Zuteilungen der Woche nicht."""
        self.aemtli("Bad", "Küche")
        woche_planen(self.wg)
        vorher = self.plan(DIESE_WOCHE)
        Mitgliedschaft.objects.create(user=make_user("tom"), wg=self.wg)
        woche_planen(self.wg)
        self.assertEqual(self.plan(DIESE_WOCHE), vorher)

    def test_gruendungswoche(self):
        """Wer die WG in dieser Woche gegründet hat, erhält trotzdem schon Ämtli."""
        wg = WG.objects.create(name="Neu")
        Mitgliedschaft.objects.create(user=make_user("neu"), wg=wg, rolle=Mitgliedschaft.ADMIN)
        Aemtli.objects.create(wg=wg, bezeichnung="Bad")
        woche_planen(wg)
        self.assertEqual(AemtliZuteilung.objects.get(aemtli__wg=wg).user.username, "neu")

    def test_wochennummer_ueber_jahreswechsel(self):
        """Die Wochen zählen über Silvester lückenlos weiter, sonst würde die Rotation springen."""
        self.assertEqual(wochennummer(date(2027, 1, 4)) - wochennummer(date(2026, 12, 28)), 1)


class VerlaufTests(F2Basis):
    """US-F2-05: Verlauf sehen."""

    def setUp(self):
        super().setUp()
        self.bad, self.kueche = self.aemtli("Bad", "Küche")
        self.client.force_login(self.lena)

    def zuteilen(self, aemtli, user, wochen_zurueck, erledigt):
        return AemtliZuteilung.objects.create(
            aemtli=aemtli, user=user, woche_start=DIESE_WOCHE - timedelta(weeks=wochen_zurueck),
            erledigt_am=timezone.now() if erledigt else None)

    def test_letzte_vier_wochen_mit_status(self):
        """US-F2-05/1: Ämtli, Person und Status der letzten 4 Wochen. Ältere Wochen fehlen."""
        for k in range(4):
            self.zuteilen(self.bad, self.marco, k, erledigt=k % 2 == 0)
        self.zuteilen(self.bad, self.sara, 4, erledigt=True)
        r = self.client.get(reverse("aemtli_verlauf"))
        self.assertEqual(len(r.context["wochen"]), 4)
        self.assertNotContains(r, (DIESE_WOCHE - timedelta(weeks=4)).strftime("%d.%m."))
        self.assertContains(r, "✓ erledigt")
        self.assertContains(r, "○ offen")
        self.assertContains(r, "marco")

    def test_bilanz_pro_person(self):
        """US-F2-05/2: Pro Person die Anzahl erledigter von zugeteilten Ämtli."""
        self.zuteilen(self.bad, self.marco, 1, erledigt=True)
        self.zuteilen(self.kueche, self.marco, 1, erledigt=False)
        self.zuteilen(self.bad, self.marco, 2, erledigt=True)
        # Die laufende Woche bei Sara einplanen: Sonst plant der Verlauf sie selbst, und ob Marco
        # dabei etwas erhält, hängt von der Wochennummer ab (jede dritte Woche wäre der Test rot)
        self.zuteilen(self.bad, self.sara, 0, erledigt=False)
        self.zuteilen(self.kueche, self.sara, 0, erledigt=False)
        r = self.client.get(reverse("aemtli_verlauf"))
        self.assertEqual(dict(r.context["pro_person"])["marco"], {"zugeteilt": 3, "erledigt": 2})
        self.assertContains(r, "2 von 3 erledigt")

    def test_junge_wg_nur_vorhandene_wochen(self):
        """US-F2-05/3: Eine WG in ihrer ersten Woche zeigt nur diese Woche."""
        r = self.client.get(reverse("aemtli_verlauf"))
        self.assertEqual([w["montag"] for w in r.context["wochen"]], [DIESE_WOCHE])

    def test_ausgetretene_und_geloeschte_bleiben_sichtbar(self):
        """Der Verlauf überlebt Austritt und Löschen. Entfallenes zählt nicht als unerledigt."""
        self.zuteilen(self.bad, self.marco, 1, erledigt=True)
        self.zuteilen(self.kueche, self.marco, 0, erledigt=False)
        Mitgliedschaft.objects.get(user=self.marco).austreten()
        self.client.post(reverse("aemtli_loeschen", args=[self.bad.pk]))
        r = self.client.get(reverse("aemtli_verlauf"))
        self.assertContains(r, "(gelöscht)")
        self.assertContains(r, "– entfallen")
        self.assertEqual(dict(r.context["pro_person"])["marco"], {"zugeteilt": 1, "erledigt": 1})


class UmteilenTests(F2Basis):
    """US-F2-06: Admin teilt ein Ämtli der laufenden Woche einer anderen Person zu."""

    def setUp(self):
        super().setUp()
        self.aemtli("Bad", "Küche", "Abfall")
        woche_planen(self.wg)
        self.z = AemtliZuteilung.objects.get(aemtli__bezeichnung="Bad", woche_start=DIESE_WOCHE)
        self.vorher = self.z.user
        self.neu = next(u for u in (self.lena, self.marco, self.sara) if u != self.vorher)
        self.client.force_login(self.lena)

    def umteilen(self, person, z=None):
        return self.client.post(reverse("aemtli_umteilen", args=[(z or self.z).pk]), {"person": person.pk})

    def test_admin_teilt_um(self):
        """US-F2-06/1: Die neue Person ist zuständig und sieht das Ämtli bei "Meine Ämtli"."""
        self.assertRedirects(self.umteilen(self.neu), reverse("aemtli_plan"))
        self.z.refresh_from_db()
        self.assertEqual(self.z.user, self.neu)
        self.client.force_login(self.neu)
        r = self.client.get(reverse("aemtli_plan"))
        self.assertIn("Bad", [z.aemtli.bezeichnung for z in r.context["meine"]])

    def test_rotation_naechste_woche_unveraendert(self):
        """US-F2-06/2: Ab nächster Woche gilt wieder die normale Rotation, als wäre nichts umgeteilt worden."""
        reihe = [self.lena, self.marco, self.sara]
        self.umteilen(self.neu)
        woche_planen(self.wg, NAECHSTE_WOCHE)
        erwartet = reihe[(reihe.index(self.vorher) + 1) % 3]
        self.assertEqual(AemtliZuteilung.objects.get(aemtli=self.z.aemtli, woche_start=NAECHSTE_WOCHE).user, erwartet)

    def test_mitglied_darf_nicht_umteilen(self):
        """US-F2-06/3"""
        self.client.force_login(self.marco)
        self.assertEqual(self.umteilen(self.marco).status_code, 403)
        self.z.refresh_from_db()
        self.assertEqual(self.z.user, self.vorher)

    def test_nur_aktive_mitglieder_der_wg(self):
        """US-F2-06/4: Fremde und ausgetretene Personen sind nicht wählbar."""
        fremd = make_user("fremd")
        Mitgliedschaft.objects.create(user=fremd, wg=WG.objects.create(name="Andere"))
        self.umteilen(fremd)
        Mitgliedschaft.objects.get(user=self.neu).austreten()
        self.umteilen(self.neu)
        self.z.refresh_from_db()
        self.assertEqual(self.z.user, self.vorher)

    def test_vergangene_woche_und_erledigtes_gesperrt(self):
        """US-F2-06/5: Nur offene Ämtli der laufenden Woche lassen sich umteilen."""
        alt = AemtliZuteilung.objects.create(aemtli=self.z.aemtli, user=self.vorher, woche_start=LETZTE_WOCHE)
        self.umteilen(self.neu, alt)
        self.z.erledigt_am = timezone.now()
        self.z.save()
        self.umteilen(self.neu)
        alt.refresh_from_db()
        self.z.refresh_from_db()
        self.assertEqual((alt.user, self.z.user), (self.vorher, self.vorher))

    def test_entfallenes_neu_vergeben(self):
        """US-F2-06/6: Das Ämtli einer ausgetretenen Person kann der Admin jemand anderem geben."""
        Mitgliedschaft.objects.get(user=self.marco).austreten()
        z = AemtliZuteilung.objects.filter(user=self.marco, woche_start=DIESE_WOCHE).first()
        self.assertTrue(z.entfallen)
        self.umteilen(self.sara, z)
        z.refresh_from_db()
        self.assertEqual((z.user, z.entfallen), (self.sara, False))
        self.client.force_login(self.sara)
        self.assertIn(z, self.client.get(reverse("aemtli_plan")).context["meine"])

    def test_formular_nur_fuer_admin(self):
        """Nur Admins sehen den Umteilen-Button."""
        self.assertContains(self.client.get(reverse("aemtli_plan")), "Umteilen")
        self.client.force_login(self.marco)
        self.assertNotContains(self.client.get(reverse("aemtli_plan")), "Umteilen")


class IntervallTests(F2Basis):
    """Ämtli, die nur alle x Wochen fällig sind (z.B. Fenster putzen)."""

    def setUp(self):
        super().setUp()
        self.client.force_login(self.lena)

    def test_intervall_erfassen(self):
        self.client.post(reverse("aemtli_verwalten"), {"bezeichnung": "Fenster", "intervall_wochen": 4})
        self.assertEqual(Aemtli.objects.get(bezeichnung="Fenster").intervall_wochen, 4)
        self.assertContains(self.client.get(reverse("aemtli_verwalten")), "alle 4 Wochen")

    def test_ohne_intervall_jede_woche(self):
        self.client.post(reverse("aemtli_verwalten"), {"bezeichnung": "Bad"})
        self.assertEqual(Aemtli.objects.get(bezeichnung="Bad").intervall_wochen, 1)

    def test_intervall_null_abgelehnt(self):
        r = self.client.post(reverse("aemtli_verwalten"), {"bezeichnung": "Fenster", "intervall_wochen": 0})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Aemtli.objects.exists())

    def test_nur_in_faelligen_wochen_geplant(self):
        """Erstellt diese Woche mit Intervall 4: fällig in Woche 0, 4, 8, sonst nicht."""
        a = Aemtli.objects.create(wg=self.wg, bezeichnung="Fenster", intervall_wochen=4)
        for k in range(9):
            woche = DIESE_WOCHE + timedelta(weeks=k)
            woche_planen(self.wg, woche)
            self.assertEqual("Fenster" in self.plan(woche), k % 4 == 0, f"Woche +{k}")
        self.assertFalse(ist_faellig(a, LETZTE_WOCHE))  # Vor der Erstellung nie

    def test_intervall_rotiert_trotzdem(self):
        """Intervall 3 in einer 3er-WG: Ohne Zählen der Vorkommen wäre es immer dieselbe Person."""
        Aemtli.objects.create(wg=self.wg, bezeichnung="Fenster", intervall_wochen=3)
        personen = []
        for k in (0, 3, 6):
            woche = DIESE_WOCHE + timedelta(weeks=k)
            woche_planen(self.wg, woche)
            personen.append(self.plan(woche)["Fenster"])
        self.assertEqual(sorted(personen), ["lena", "marco", "sara"])

    def test_intervall_eins_rotiert_wie_bisher(self):
        """Bestehende Ämtli (Intervall 1) dürfen durch die Intervall-Logik nicht anders verteilt werden."""
        self.aemtli("Bad", "Küche")
        woche_planen(self.wg)
        reihe = ["lena", "marco", "sara"]
        erwartet = {n: reihe[(i + wochennummer(DIESE_WOCHE)) % 3] for i, n in enumerate(["Bad", "Küche"])}
        self.assertEqual(self.plan(DIESE_WOCHE), erwartet)

    def test_intervall_aendern_plant_sofort_ein(self):
        """Wird ein Ämtli durchs Bearbeiten diese Woche fällig, erscheint es gleich im Plan."""
        a = Aemtli.objects.create(wg=self.wg, bezeichnung="Fenster", intervall_wochen=4)
        Aemtli.objects.filter(pk=a.pk).update(erstellt_am=timezone.now() - timedelta(weeks=1))
        woche_planen(self.wg)
        self.assertNotIn("Fenster", self.plan(DIESE_WOCHE))
        self.client.post(reverse("aemtli_bearbeiten", args=[a.pk]), {"bezeichnung": "Fenster", "intervall_wochen": 1})
        self.assertIn("Fenster", self.plan(DIESE_WOCHE))


class VorschauTests(F2Basis):
    """Im Plan steht, was man nächste Woche hat."""

    def test_naechste_woche_im_plan(self):
        self.aemtli("Bad", "Küche", "Abfall")
        self.client.force_login(self.marco)
        r = self.client.get(reverse("aemtli_plan"))
        woche_planen(self.wg, NAECHSTE_WOCHE)             # Erst danach speichern, um die Vorschau zu prüfen
        marcos = [a for a, p in self.plan(NAECHSTE_WOCHE).items() if p == "marco"]
        self.assertEqual([a.bezeichnung for a in r.context["meine_naechste"]], marcos)

    def test_vorschau_speichert_nichts(self):
        self.aemtli("Bad")
        vorschau(self.wg, NAECHSTE_WOCHE)
        self.assertFalse(AemtliZuteilung.objects.filter(woche_start=NAECHSTE_WOCHE).exists())

    def test_vorschau_ohne_faellige_aemtli(self):
        Aemtli.objects.create(wg=self.wg, bezeichnung="Fenster", intervall_wochen=4)
        self.assertEqual(vorschau(self.wg, NAECHSTE_WOCHE), [])
        self.client.force_login(self.marco)
        self.assertContains(self.client.get(reverse("aemtli_plan")), "geniess die Pause")

    def test_geplante_woche_gilt(self):
        """Ist die nächste Woche schon gespeichert (z.B. umgeteilt), zeigt die Vorschau genau das."""
        self.aemtli("Bad")
        woche_planen(self.wg, NAECHSTE_WOCHE)
        AemtliZuteilung.objects.filter(woche_start=NAECHSTE_WOCHE).update(user=self.sara)
        self.assertEqual([(a.bezeichnung, u) for a, u in vorschau(self.wg, NAECHSTE_WOCHE)], [("Bad", self.sara)])

