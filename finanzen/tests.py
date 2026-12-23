# Automatische Tests für Feature F3 (Ausgaben & Saldo) und F4 (Einkaufsliste).
# Ausführen mit: python manage.py test
# Die Tests orientieren sich an den Akzeptanzkriterien von US-F3-01 bis US-F3-03 und US-F4-01 bis US-F4-03.

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from wg.models import Mitgliedschaft, WG

from .models import Artikel, Ausgabe, Rueckzahlung
from .saldo import aufteilen, ausgabe_speichern, saldi_fuer, saldo_zwischen

User = get_user_model()
D = Decimal                                               # Kurzschreibweise: D("10.00")


class Grundlage(TestCase):
    """WG mit Lena (Admin), Marco und Sara."""

    def setUp(self):
        self.wg = WG.objects.create(name="WG Seeblick")
        self.lena = self.mitglied("lena", Mitgliedschaft.ADMIN)
        self.marco = self.mitglied("marco")
        self.sara = self.mitglied("sara")

    def mitglied(self, name, rolle=Mitgliedschaft.MITGLIED, wg=None):
        user = User.objects.create_user(name, password="pw12345!x")
        return Mitgliedschaft.objects.create(user=user, wg=wg or self.wg, rolle=rolle)

    def ausgabe(self, betrag, bezahlt_von, beteiligte, text="Znacht"):
        """Hilfsfunktion: Ausgabe direkt (ohne Formular) anlegen."""
        a = Ausgabe(beschreibung=text, betrag=D(betrag), datum=timezone.localdate(),
                    bezahlt_von=bezahlt_von, erfasst_von=bezahlt_von)
        return ausgabe_speichern(a, beteiligte)


class AufteilenTests(TestCase):
    """US-F3-01: Der Betrag wird gleichmässig und auf den Rappen genau aufgeteilt."""

    def test_rappengenau(self):
        anteile = [b for _, b in aufteilen(D("10.00"), ["A", "B", "C"])]
        self.assertEqual(anteile, [D("3.34"), D("3.33"), D("3.33")])
        self.assertEqual(sum(anteile), D("10.00"))        # Summe stimmt genau

    def test_gleichmaessig(self):
        anteile = [b for _, b in aufteilen(D("45.00"), ["A", "B", "C"])]
        self.assertEqual(anteile, [D("15.00")] * 3)

    def test_viele_krumme_betraege(self):
        """Für viele verschiedene Beträge ist die Summe der Anteile immer gleich dem Betrag."""
        for rappen in range(1, 2000, 7):
            betrag = D(rappen) / 100
            for n in range(1, 6):
                self.assertEqual(sum(b for _, b in aufteilen(betrag, list(range(n)))), betrag)


class AusgabeErfassenTests(Grundlage):
    """US-F3-01: Ausgabe erfassen und aufteilen."""

    def setUp(self):
        super().setUp()
        self.client.force_login(self.lena.user)

    def daten(self, **extra):
        """Standard-Formulardaten für eine Ausgabe."""
        d = {"beschreibung": "Znacht", "betrag": "30.00", "datum": "2026-12-14",
             "bezahlt_von": self.lena.pk, "beteiligte": [self.lena.pk, self.marco.pk, self.sara.pk]}
        d.update(extra)
        return d

    def test_ausgabe_erfassen_und_aufteilen(self):
        """Ausgabe mit Betrag, Beschreibung, Datum und zahlender Person; nur ausgewählte Personen tragen Anteile."""
        self.client.post(reverse("ausgabe_neu"), self.daten(beteiligte=[self.lena.pk, self.marco.pk]))
        a = Ausgabe.objects.get()
        self.assertEqual((a.beschreibung, a.betrag, a.bezahlt_von), ("Znacht", D("30.00"), self.lena))
        anteile = {x.schuldner: x.betrag for x in a.anteile.all()}
        self.assertEqual(anteile, {self.lena: D("15.00"), self.marco: D("15.00")})  # Sara ist nicht dabei

    def test_betrag_muss_positiv_sein(self):
        """Ein Betrag von 0 oder weniger wird abgelehnt."""
        for betrag in ["0", "-5"]:
            self.client.post(reverse("ausgabe_neu"), self.daten(betrag=betrag))
        self.assertFalse(Ausgabe.objects.exists())

    def test_mindestens_eine_person(self):
        """Ohne beteiligte Personen kann nicht aufgeteilt werden."""
        self.client.post(reverse("ausgabe_neu"), self.daten(beteiligte=[]))
        self.assertFalse(Ausgabe.objects.exists())

    def test_fremde_person_nicht_waehlbar(self):
        """Personen aus einer anderen WG können nicht ausgewählt werden."""
        fremd = self.mitglied("fremd", wg=WG.objects.create(name="Andere"))
        self.client.post(reverse("ausgabe_neu"), self.daten(beteiligte=[self.lena.pk, fremd.pk]))
        self.assertFalse(Ausgabe.objects.exists())

    def test_eigene_ausgabe_bearbeiten(self):
        """Eine selbst erfasste Ausgabe kann bearbeitet werden; die Anteile werden neu berechnet."""
        a = self.ausgabe("30.00", self.lena, [self.lena, self.marco, self.sara])
        self.client.post(reverse("ausgabe_bearbeiten", args=[a.pk]), self.daten(betrag="20.00", beteiligte=[self.lena.pk, self.marco.pk]))
        a.refresh_from_db()
        self.assertEqual(a.betrag, D("20.00"))
        self.assertEqual(sorted(x.betrag for x in a.anteile.all()), [D("10.00"), D("10.00")])

    def test_eigene_ausgabe_loeschen(self):
        a = self.ausgabe("30.00", self.lena, [self.lena, self.marco])
        self.client.post(reverse("ausgabe_loeschen", args=[a.pk]))
        self.assertFalse(Ausgabe.objects.exists())

    def test_fremde_ausgabe_nicht_bearbeiten(self):
        """Ausgaben, die jemand anderes erfasst hat, darf man nicht ändern oder löschen."""
        a = self.ausgabe("30.00", self.marco, [self.lena, self.marco])
        self.assertEqual(self.client.get(reverse("ausgabe_bearbeiten", args=[a.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse("ausgabe_loeschen", args=[a.pk])).status_code, 403)


class SaldoTests(Grundlage):
    """US-F3-02: Saldo "wer schuldet wem"."""

    def test_saldo_gegenueber_jedem(self):
        """Lena zahlt 30.- für alle drei: Marco und Sara schulden ihr je 10.-."""
        self.ausgabe("30.00", self.lena, [self.lena, self.marco, self.sara])
        self.assertEqual(saldo_zwischen(self.lena, self.marco), D("10.00"))   # positiv = Marco schuldet Lena
        self.assertEqual(saldo_zwischen(self.marco, self.lena), D("-10.00"))  # aus Marcos Sicht negativ

    def test_eigener_anteil_zaehlt_nicht(self):
        """Den Anteil, den die zahlende Person selbst trägt, schuldet niemand."""
        self.ausgabe("10.00", self.lena, [self.lena])
        self.assertEqual(saldo_zwischen(self.lena, self.marco), D("0.00"))

    def test_summe_aller_saldi_ist_null(self):
        """Die Summe aller Saldi in der WG ergibt 0."""
        self.ausgabe("10.00", self.lena, [self.lena, self.marco, self.sara])
        self.ausgabe("47.35", self.marco, [self.lena, self.marco, self.sara])
        self.ausgabe("13.10", self.sara, [self.marco, self.sara])
        alle = [self.lena, self.marco, self.sara]
        total = sum(saldo_zwischen(a, b) for a in alle for b in alle if a != b)
        self.assertEqual(total, D("0.00"))

    def test_saldo_nach_loeschen_aktuell(self):
        """Nach dem Löschen einer Ausgabe ist der Saldo sofort wieder aktuell."""
        a = self.ausgabe("30.00", self.lena, [self.lena, self.marco, self.sara])
        a.delete()
        self.assertEqual(saldo_zwischen(self.lena, self.marco), D("0.00"))

    def test_uebersicht_zeigt_saldo_und_ausgaben(self):
        """Marco sieht, dass er Lena etwas schuldet, und die Ausgabe, aus der das kommt."""
        self.ausgabe("30.00", self.lena, [self.lena, self.marco, self.sara], text="Pizza")
        self.client.force_login(self.marco.user)
        r = self.client.get(reverse("finanzen_uebersicht"))
        self.assertContains(r, "du schuldest")
        self.assertContains(r, "CHF 10.00")
        self.assertContains(r, "Pizza")
        r = self.client.get(reverse("saldo_detail", args=[self.lena.pk]))  # Detail: woraus besteht der Saldo?
        self.assertContains(r, "Pizza")

    def test_ausgetretene_mit_offenem_saldo_sichtbar(self):
        """Wer ausgetreten ist und noch Schulden hat, bleibt in der Übersicht sichtbar."""
        self.ausgabe("30.00", self.lena, [self.lena, self.marco, self.sara])
        self.marco.ausgetreten_am = timezone.now()
        self.marco.save()
        personen = [s["person"] for s in saldi_fuer(self.lena)]
        self.assertIn(self.marco, personen)


class RueckzahlungTests(Grundlage):
    """US-F3-03: Schulden als beglichen markieren."""

    def setUp(self):
        super().setUp()
        self.ausgabe("30.00", self.lena, [self.lena, self.marco, self.sara])  # Marco schuldet Lena 10.-
        self.client.force_login(self.marco.user)

    def test_rueckzahlung_reduziert_saldo(self):
        """Marco zahlt Lena 10.- zurück, danach sind sie quitt. Das Datum wird gespeichert."""
        self.client.post(reverse("rueckzahlung_neu"), {"an": self.lena.pk, "betrag": "10.00", "datum": "2026-12-15"})
        r = Rueckzahlung.objects.get()
        self.assertEqual((r.von, r.an, str(r.datum)), (self.marco, self.lena, "2026-12-15"))
        self.assertEqual(saldo_zwischen(self.lena, self.marco), D("0.00"))

    def test_betrag_muss_positiv_sein(self):
        self.client.post(reverse("rueckzahlung_neu"), {"an": self.lena.pk, "betrag": "0", "datum": "2026-12-15"})
        self.assertFalse(Rueckzahlung.objects.exists())

    def test_nicht_an_sich_selbst(self):
        self.client.post(reverse("rueckzahlung_neu"), {"an": self.marco.pk, "betrag": "5", "datum": "2026-12-15"})
        self.assertFalse(Rueckzahlung.objects.exists())

    def test_empfaenger_sieht_zahlung(self):
        """Lena sieht Marcos Zahlung in ihrer Übersicht."""
        Rueckzahlung.objects.create(von=self.marco, an=self.lena, betrag=D("10.00"), datum=timezone.localdate())
        self.client.force_login(self.lena.user)
        self.assertContains(self.client.get(reverse("finanzen_uebersicht")), "marco an dich")

    def zahlung(self):
        """Marcos Zahlung von 10.- an Lena, danach sind die beiden quitt."""
        return Rueckzahlung.objects.create(von=self.marco, an=self.lena, betrag=D("10.00"), datum=timezone.localdate())

    def test_eigene_zahlung_loeschen(self):
        """PDF US-F3-03/4: Nach dem Löschen einer irrtümlichen Zahlung ist die Schuld wieder offen."""
        z = self.zahlung()
        self.assertEqual(saldo_zwischen(self.lena, self.marco), D("0.00"))
        r = self.client.post(reverse("rueckzahlung_loeschen", args=[z.pk]))
        self.assertRedirects(r, reverse("finanzen_uebersicht"))
        self.assertFalse(Rueckzahlung.objects.exists())
        self.assertEqual(saldo_zwischen(self.lena, self.marco), D("10.00"))

    def test_fremde_zahlung_nicht_loeschbar(self):
        """PDF US-F3-03/4: Die empfangende Person erhält 403, eine andere WG 404."""
        url = reverse("rueckzahlung_loeschen", args=[self.zahlung().pk])
        self.client.force_login(self.lena.user)
        self.assertEqual(self.client.post(url).status_code, 403)
        fremd = self.mitglied("fremd", Mitgliedschaft.ADMIN, wg=WG.objects.create(name="Andere"))
        self.client.force_login(fremd.user)
        self.assertEqual(self.client.post(url).status_code, 404)
        self.assertTrue(Rueckzahlung.objects.exists())

    def test_zahlung_loeschen_nur_per_post(self):
        """PDF US-F3-03/4: Ein blosser Aufruf der Adresse löscht nichts."""
        r = self.client.get(reverse("rueckzahlung_loeschen", args=[self.zahlung().pk]))
        self.assertEqual(r.status_code, 405)
        self.assertTrue(Rueckzahlung.objects.exists())

    def test_loeschen_knopf_nur_bei_eigenen_zahlungen(self):
        """PDF US-F3-03/4: Marco sieht den Knopf bei seiner Zahlung, Lena als Empfängerin nicht."""
        url = reverse("rueckzahlung_loeschen", args=[self.zahlung().pk])
        self.assertContains(self.client.get(reverse("finanzen_uebersicht")), url)
        self.client.force_login(self.lena.user)
        self.assertNotContains(self.client.get(reverse("finanzen_uebersicht")), url)


class EinkaufslisteTests(Grundlage):
    """US-F4-01 und US-F4-02: Artikel hinzufügen, löschen, abhaken."""

    def setUp(self):
        super().setUp()
        self.client.force_login(self.sara.user)

    def test_artikel_hinzufuegen(self):
        """Artikel mit Bezeichnung und optionaler Menge; alle Mitglieder sehen dieselbe Liste."""
        self.client.post(reverse("einkaufsliste"), {"bezeichnung": "WC-Papier", "menge": "1 Pack"})
        self.client.post(reverse("einkaufsliste"), {"bezeichnung": "Milch", "menge": ""})
        self.assertEqual(Artikel.objects.filter(wg=self.wg).count(), 2)
        self.client.force_login(self.marco.user)
        self.assertContains(self.client.get(reverse("einkaufsliste")), "WC-Papier")

    def test_ohne_bezeichnung_nicht_gespeichert(self):
        self.client.post(reverse("einkaufsliste"), {"bezeichnung": "", "menge": "2"})
        self.assertFalse(Artikel.objects.exists())

    def test_artikel_loeschen(self):
        a = Artikel.objects.create(wg=self.wg, bezeichnung="Brot")
        self.client.post(reverse("artikel_loeschen", args=[a.pk]))
        self.assertFalse(Artikel.objects.exists())

    def test_artikel_bearbeiten(self):
        """PDF US-F4-01/3: Bezeichnung und Menge lassen sich ändern, die Liste führt zum Formular."""
        a = Artikel.objects.create(wg=self.wg, bezeichnung="Brot", menge="1")
        url = reverse("artikel_bearbeiten", args=[a.pk])
        self.assertContains(self.client.get(reverse("einkaufsliste")), url)
        self.assertContains(self.client.get(url), "«Brot» bearbeiten")
        self.assertRedirects(self.client.post(url, {"bezeichnung": "Vollkornbrot", "menge": "2"}),
                             reverse("einkaufsliste"))
        a.refresh_from_db()
        self.assertEqual((a.bezeichnung, a.menge, a.wg), ("Vollkornbrot", "2", self.wg))

    def test_bearbeiten_ohne_bezeichnung_behaelt_alten_wert(self):
        """PDF US-F4-01/3: Eine leere Bezeichnung wird abgelehnt."""
        a = Artikel.objects.create(wg=self.wg, bezeichnung="Brot", menge="1")
        r = self.client.post(reverse("artikel_bearbeiten", args=[a.pk]), {"bezeichnung": "", "menge": "2"})
        self.assertTrue(r.context["form"].has_error("bezeichnung"))
        a.refresh_from_db()
        self.assertEqual((a.bezeichnung, a.menge), ("Brot", "1"))

    def test_bearbeiten_gesperrt(self):
        """PDF US-F4-01/3: Artikel einer anderen WG und schon umgewandelte Artikel ergeben 404."""
        fremd = Artikel.objects.create(wg=WG.objects.create(name="Andere"), bezeichnung="Brot")
        umgewandelt = Artikel.objects.create(wg=self.wg, bezeichnung="Brot", gekauft_am=timezone.now(),
                                             gekauft_von=self.sara, ausgabe=self.ausgabe("5.00", self.sara, [self.sara]))
        for a in (fremd, umgewandelt):
            r = self.client.post(reverse("artikel_bearbeiten", args=[a.pk]), {"bezeichnung": "Neu", "menge": ""})
            self.assertEqual(r.status_code, 404)
            a.refresh_from_db()
            self.assertEqual(a.bezeichnung, "Brot")

    def test_abhaken_mit_person_und_rueckgaengig(self):
        """Abhaken speichert, wer es war; nochmals antippen macht es rückgängig."""
        a = Artikel.objects.create(wg=self.wg, bezeichnung="Brot")
        self.client.post(reverse("artikel_abhaken", args=[a.pk]))
        a.refresh_from_db()
        self.assertTrue(a.ist_gekauft)
        self.assertEqual(a.gekauft_von, self.sara)
        self.client.post(reverse("artikel_abhaken", args=[a.pk]))
        a.refresh_from_db()
        self.assertFalse(a.ist_gekauft)

    def test_fremde_liste_unsichtbar(self):
        andere = WG.objects.create(name="Andere")
        Artikel.objects.create(wg=andere, bezeichnung="Geheimer Artikel")
        self.assertNotContains(self.client.get(reverse("einkaufsliste")), "Geheimer Artikel")


class UmwandelnTests(Grundlage):
    """US-F4-03: Einkauf in Ausgabe umwandeln."""

    def setUp(self):
        super().setUp()
        jetzt = timezone.now()
        self.milch = Artikel.objects.create(wg=self.wg, bezeichnung="Milch", gekauft_am=jetzt, gekauft_von=self.marco)
        self.brot = Artikel.objects.create(wg=self.wg, bezeichnung="Brot", gekauft_am=jetzt, gekauft_von=self.marco)
        self.offen = Artikel.objects.create(wg=self.wg, bezeichnung="Eier")  # nicht gekauft
        self.client.force_login(self.marco.user)

    def test_umwandeln(self):
        """Ausgabe mit den Artikeln in der Beschreibung, fliesst in den Saldo ein, Artikel verschwinden von der Liste."""
        self.client.post(reverse("umwandeln"), {
            "artikel": [self.milch.pk, self.brot.pk], "betrag": "6.00",
            "bezahlt_von": self.marco.pk, "beteiligte": [self.lena.pk, self.marco.pk, self.sara.pk]})
        a = Ausgabe.objects.get()
        self.assertIn("Milch", a.beschreibung)
        self.assertIn("Brot", a.beschreibung)
        self.assertEqual(saldo_zwischen(self.marco, self.lena), D("2.00"))
        r = self.client.get(reverse("einkaufsliste"))
        auf_liste = r.context["offen"] + r.context["gekauft"]
        self.assertEqual(auf_liste, [self.offen])         # Milch und Brot sind weg, nur die Eier bleiben

    def test_nur_gekaufte_artikel(self):
        """Nicht abgehakte Artikel können nicht umgewandelt werden."""
        self.client.post(reverse("umwandeln"), {
            "artikel": [self.offen.pk], "betrag": "3.00",
            "bezahlt_von": self.marco.pk, "beteiligte": [self.marco.pk]})
        self.assertFalse(Ausgabe.objects.exists())

    def test_ausgabe_loeschen_gibt_artikel_frei(self):
        """Wird die Ausgabe gelöscht, erscheinen die Artikel wieder und können erneut umgewandelt werden."""
        a = self.ausgabe("6.00", self.marco, [self.marco, self.lena])
        Artikel.objects.filter(pk=self.milch.pk).update(ausgabe=a)
        a.delete()
        self.milch.refresh_from_db()
        self.assertIsNone(self.milch.ausgabe)
