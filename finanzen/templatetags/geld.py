# Eigener Template-Filter für Geldbeträge: {{ betrag|chf }} -> "CHF 45.00"
# (Django würde mit de-ch sonst "45,00" anzeigen; in der Schweiz schreibt man Franken mit Punkt.)
# Verwendung im Template: {% load geld %} und dann {{ a.betrag|chf }}

from decimal import Decimal

from django import template

register = template.Library()


@register.filter
def chf(betrag):
    """Formatiert einen Betrag immer mit zwei Nachkommastellen und Punkt."""
    if betrag is None or betrag == "":
        return "–"
    return f"CHF {Decimal(betrag):.2f}"
