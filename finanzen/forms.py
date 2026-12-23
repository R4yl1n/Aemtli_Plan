# Formulare der App "finanzen".

from decimal import Decimal

from django import forms
from django.db.models import Q                            # Für "oder"-Bedingungen in Abfragen
from django.utils import timezone

from wg.models import Mitgliedschaft

from .models import Artikel, Ausgabe, Rueckzahlung


class PersonenAuswahl(forms.ModelMultipleChoiceField):
    """Checkboxen mit den Namen der Mitbewohner."""
    widget = forms.CheckboxSelectMultiple

    def label_from_instance(self, obj):
        return obj.name                                   # "lena" statt "lena in WG Seeblick"


class PersonWahl(forms.ModelChoiceField):
    """Auswahlliste mit den Namen der Mitbewohner."""
    def label_from_instance(self, obj):
        return obj.name


def aktiv_oder_beteiligt(ausgabe):
    """Filter: aktive Mitglieder ODER Personen, die schon an dieser Ausgabe beteiligt sind."""
    return Q(ausgetreten_am__isnull=True) | Q(anteile__ausgabe=ausgabe) | Q(bezahlte_ausgaben=ausgabe)


class AusgabeForm(forms.ModelForm):
    """Ausgabe erfassen oder bearbeiten und auf Mitbewohner aufteilen (US-F3-01)."""
    bezahlt_von = PersonWahl(queryset=Mitgliedschaft.objects.none(), label="Bezahlt von")
    beteiligte = PersonenAuswahl(queryset=Mitgliedschaft.objects.none(), label="Aufteilen auf")

    class Meta:
        model = Ausgabe
        fields = ["beschreibung", "betrag", "datum", "bezahlt_von"]
        labels = {"beschreibung": "Wofür?", "betrag": "Betrag (CHF)", "datum": "Datum"}
        widgets = {
            "beschreibung": forms.TextInput(attrs={"placeholder": "z.B. Znacht Pizza"}),
            "betrag": forms.NumberInput(attrs={"step": "0.01", "min": "0.01", "placeholder": "0.00"}),
            "datum": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        }

    def __init__(self, *args, wg, ich, **kwargs):
        """wg = eigene WG (nur deren Mitglieder sind auswählbar), ich = wer gerade eingeloggt ist."""
        super().__init__(*args, **kwargs)
        personen = Mitgliedschaft.objects.aktive().filter(wg=wg).select_related("user")
        if self.instance.pk:                              # Beim Bearbeiten auch bisherige (evtl. ausgetretene) Personen erlauben
            personen = (Mitgliedschaft.objects.filter(wg=wg)
                        .filter(aktiv_oder_beteiligt(self.instance)).select_related("user").distinct())
            self.fields["beteiligte"].initial = [a.schuldner_id for a in self.instance.anteile.all()]
        else:
            self.fields["bezahlt_von"].initial = ich      # Standard: ich habe bezahlt
            self.fields["beteiligte"].initial = [p.pk for p in personen]  # Standard: alle teilen
            self.fields["datum"].initial = timezone.localdate()  # Standard: heute
        self.fields["bezahlt_von"].queryset = personen
        self.fields["beteiligte"].queryset = personen


class RueckzahlungForm(forms.ModelForm):
    """Zahlung an einen Mitbewohner erfassen, um Schulden zu begleichen (US-F3-03)."""
    an = PersonWahl(queryset=Mitgliedschaft.objects.none(), label="An wen?")

    class Meta:
        model = Rueckzahlung
        fields = ["an", "betrag", "datum"]
        labels = {"betrag": "Betrag (CHF)", "datum": "Datum"}
        widgets = {
            "betrag": forms.NumberInput(attrs={"step": "0.01", "min": "0.01", "placeholder": "0.00"}),
            "datum": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        }

    def __init__(self, *args, ich, **kwargs):
        super().__init__(*args, **kwargs)
        # Alle aus der eigenen WG ausser mir selbst (auch Ausgetretene, damit man ihnen noch zurückzahlen kann)
        self.fields["an"].queryset = Mitgliedschaft.objects.filter(wg=ich.wg).exclude(pk=ich.pk).select_related("user")
        self.fields["datum"].initial = timezone.localdate()


class ArtikelForm(forms.ModelForm):
    """Artikel auf die Einkaufsliste setzen (US-F4-01)."""
    class Meta:
        model = Artikel
        fields = ["bezeichnung", "menge"]
        labels = {"bezeichnung": "Was fehlt?", "menge": "Menge"}
        widgets = {
            "bezeichnung": forms.TextInput(attrs={"placeholder": "z.B. Milch"}),
            "menge": forms.TextInput(attrs={"placeholder": "z.B. 2 Liter"}),
        }


class UmwandelnForm(forms.Form):
    """Abgehakte Artikel in eine gemeinsame Ausgabe umwandeln (US-F4-03)."""
    artikel = forms.ModelMultipleChoiceField(
        queryset=Artikel.objects.none(), widget=forms.CheckboxSelectMultiple, label="Gekaufte Artikel",
    )
    betrag = forms.DecimalField(
        label="Bezahlter Betrag (CHF)", max_digits=10, decimal_places=2, min_value=Decimal("0.01"),
        widget=forms.NumberInput(attrs={"step": "0.01", "min": "0.01", "placeholder": "0.00"}),
    )
    bezahlt_von = PersonWahl(queryset=Mitgliedschaft.objects.none(), label="Bezahlt von")
    beteiligte = PersonenAuswahl(queryset=Mitgliedschaft.objects.none(), label="Aufteilen auf")

    def __init__(self, *args, wg, ich, **kwargs):
        super().__init__(*args, **kwargs)
        personen = Mitgliedschaft.objects.aktive().filter(wg=wg).select_related("user")
        gekauft = Artikel.objects.filter(wg=wg, gekauft_am__isnull=False, ausgabe__isnull=True)  # noch nicht umgewandelt
        self.fields["artikel"].queryset = gekauft
        self.fields["artikel"].initial = [a.pk for a in gekauft]
        self.fields["bezahlt_von"].queryset = personen
        self.fields["bezahlt_von"].initial = ich
        self.fields["beteiligte"].queryset = personen
        self.fields["beteiligte"].initial = [p.pk for p in personen]
