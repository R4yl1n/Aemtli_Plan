# URL-Routen der App "aemtli" (in aemtli_plan/urls.py unter /aemtli/ eingebunden).

from django.urls import path

from . import views

urlpatterns = [
    path("", views.plan, name="aemtli_plan"),
    path("zuteilung/<int:pk>/status/", views.status_setzen, name="aemtli_status"),
    path("zuteilung/<int:pk>/umteilen/", views.umteilen, name="aemtli_umteilen"),
    path("verwalten/", views.verwalten, name="aemtli_verwalten"),
    path("<int:pk>/bearbeiten/", views.bearbeiten, name="aemtli_bearbeiten"),
    path("<int:pk>/loeschen/", views.loeschen, name="aemtli_loeschen"),
    path("verlauf/", views.verlauf, name="aemtli_verlauf"),
]
