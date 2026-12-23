# URL-Routen der App "finanzen" (werden in aemtli_plan/urls.py unter /finanzen/ eingebunden).

from django.urls import path

from . import views

urlpatterns = [
    path("", views.uebersicht, name="finanzen_uebersicht"),                              # Saldo + Ausgaben
    path("saldo/<int:pk>/", views.saldo_detail, name="saldo_detail"),                    # Saldo mit einer Person im Detail
    path("ausgabe/neu/", views.ausgabe_neu, name="ausgabe_neu"),
    path("ausgabe/<int:pk>/", views.ausgabe_bearbeiten, name="ausgabe_bearbeiten"),
    path("ausgabe/<int:pk>/loeschen/", views.ausgabe_loeschen, name="ausgabe_loeschen"),
    path("zahlung/neu/", views.rueckzahlung_neu, name="rueckzahlung_neu"),
    path("zahlung/<int:pk>/loeschen/", views.rueckzahlung_loeschen, name="rueckzahlung_loeschen"),
    path("einkaufsliste/", views.einkaufsliste, name="einkaufsliste"),                   # F4
    path("einkaufsliste/<int:pk>/abhaken/", views.artikel_abhaken, name="artikel_abhaken"),
    path("einkaufsliste/<int:pk>/bearbeiten/", views.artikel_bearbeiten, name="artikel_bearbeiten"),
    path("einkaufsliste/<int:pk>/loeschen/", views.artikel_loeschen, name="artikel_loeschen"),
    path("einkaufsliste/umwandeln/", views.umwandeln, name="umwandeln"),
]
