# Formulare der App "aemtli".

from django import forms
from django.contrib.auth import get_user_model

from .models import Aemtli


class UmteilenForm(forms.Form):
    """Admin gibt eine Zuteilung der laufenden Woche einer anderen Person (US-F2-06).
    Nur aktive Mitglieder der eigenen WG sind wählbar, sonst könnte man per manipuliertem
    Formular jemanden aus einer fremden WG oder eine ausgetretene Person eintragen."""
    person = forms.ModelChoiceField(queryset=None)

    def __init__(self, *args, wg, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["person"].queryset = get_user_model().objects.filter(
            mitgliedschaften__wg=wg, mitgliedschaften__ausgetreten_am__isnull=True)


class AemtliForm(forms.ModelForm):
    """Ämtli erfassen oder umbenennen (US-F2-01). Braucht die WG, um doppelte Namen zu erkennen."""

    class Meta:
        model = Aemtli
        fields = ["bezeichnung", "beschreibung", "intervall_wochen"]
        labels = {"bezeichnung": "Name", "beschreibung": "Beschreibung (optional)", "intervall_wochen": "Alle wie viele Wochen?"}
        help_texts = {"intervall_wochen": "1 = jede Woche, 4 = alle vier Wochen"}
        widgets = {"beschreibung": forms.Textarea(attrs={"rows": 2}), "intervall_wochen": forms.NumberInput(attrs={"min": 1})}

    def __init__(self, *args, wg, **kwargs):
        super().__init__(*args, **kwargs)
        self.wg = wg
        # Leer lassen heisst "jede Woche": der häufigste Fall soll ohne Eingabe gehen
        self.fields["intervall_wochen"].required = False

    def clean_intervall_wochen(self):
        wert = self.cleaned_data["intervall_wochen"]
        return 1 if wert is None else wert                # Nur leer wird 1; eine 0 soll die Fehlermeldung auslösen

    def clean_bezeichnung(self):
        """Lehnt einen Namen ab, den ein anderes aktives Ämtli der WG schon trägt (US-F2-01/3).
        Gross/klein zählt nicht, sonst stünden «Bad» und «bad» nebeneinander im Plan.
        Die DB prüft das zwar auch, aber nur hier gibt es eine verständliche Meldung."""
        name = self.cleaned_data["bezeichnung"]
        doppelt = (Aemtli.objects.aktive()
                   .filter(wg=self.wg, bezeichnung__iexact=name)
                   .exclude(pk=self.instance.pk))         # Beim Bearbeiten den eigenen Namen nicht als doppelt werten
        if doppelt.exists():
            raise forms.ValidationError("In deiner WG gibt es schon ein Ämtli mit diesem Namen.")
        return name
