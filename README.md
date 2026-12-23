# Ämtli

Web-App für Wohngemeinschaften: Ämtliplan mit automatischer wöchentlicher Rotation, gemeinsame Ausgaben mit Saldo («wer schuldet wem»), gemeinsame Einkaufsliste und Mitbewohner-Einladung per Code. Gebaut mit Django und SQLite.

## Stand

| Feature | Stand |
|---|---|
| Registrierung, Login, Logout | umgesetzt |
| **F1** WG erstellen, beitreten (Code oder Einladungslink), umbenennen, Mitglieder verwalten (beim Entfernen wird der Code automatisch erneuert), verlassen, löschen | umgesetzt (US-F1-01 bis US-F1-08) |
| **F2** Ämtliplan mit wöchentlicher Rotation, Intervall pro Ämtli (z.B. alle 4 Wochen), Vorschau auf die nächste Woche, Abhaken, Verlauf der letzten 4 Wochen, Umteilen durch Admins | umgesetzt (US-F2-01 bis US-F2-06) |
| **F3** Ausgaben rappengenau aufteilen, eigene Ausgaben bearbeiten/löschen, Saldo pro Person mit Detail, Rückzahlungen erfassen und eigene löschen | umgesetzt (US-F3-01 bis US-F3-03) |
| **F4** Einkaufsliste: Artikel erfassen, bearbeiten, löschen, abhaken (mit Person), gekaufte Artikel in eine Ausgabe umwandeln | umgesetzt (US-F4-01 bis US-F4-03) |

## Starten

Python 3.14 (getestet), dann:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

Die App läuft danach unter http://127.0.0.1:8000/.

## Umgebungsvariablen

Alle sind optional. Ohne sie läuft die App lokal mit Entwicklungs-Einstellungen.

| Variable | Bedeutung | Standard |
|---|---|---|
| `DJANGO_DEBUG` | `1` = Debug-Modus an, `0` = aus | `1` |
| `DJANGO_SECRET_KEY` | Geheimer Schlüssel von Django, **Pflicht mit `DJANGO_DEBUG=0`** | unsicherer Entwicklungs-Schlüssel (nur mit Debug) |
| `DJANGO_ALLOWED_HOSTS` | Erlaubte Hostnamen, kommagetrennt | leer (mit Debug reicht das für localhost) |
| `DJANGO_HTTPS` | Mit `DJANGO_DEBUG=0`: `1` = HTTPS-Weiterleitung, sichere Cookies und HSTS; `0` = aus | `1` |
| `DJANGO_HSTS_SECONDS` | Dauer von HSTS in Sekunden | `3600` |

Lokal ohne Debug testen (ohne HTTPS):

```bash
DJANGO_DEBUG=0 DJANGO_HTTPS=0 DJANGO_ALLOWED_HOSTS=127.0.0.1,localhost \
DJANGO_SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(50))')" \
python manage.py runserver --insecure
```

`--insecure` liefert ohne Debug trotzdem die CSS- und JS-Dateien aus. Auf einem echten Server übernimmt das der Webserver.

## Tests

```bash
python manage.py test
```

### Manuell durchspielen

Drei Benutzer registrieren (am einfachsten in verschiedenen Browsern oder privaten Fenstern), dann:

1. **Admin** erstellt eine WG, benennt sie um und kopiert den Einladungslink.
2. **Mitglied 1** öffnet den Link, der Code ist schon eingefüllt, und tritt bei. **Mitglied 2** tritt mit dem Code bei, kleingeschrieben.
3. **Admin** erfasst unter «Ämtli verwalten» drei Ämtli. Im Ämtliplan hat jede Person eines, und unter «Nächste Woche für dich» steht, was als Nächstes kommt. Ein viertes Ämtli «Fenster» mit «alle 4 Wochen» erscheint diese Woche und dann erst wieder in vier Wochen.
4. **Mitglied 1** hakt sein Ämtli ab und sieht «✓ erledigt». Die anderen sehen im Plan auch das Datum. Ein fremdes Ämtli kann es nicht abhaken.
5. **Admin** teilt ein offenes Ämtli um. Die neue Person sieht es unter «Meine Ämtli».
6. **Admin** entfernt Mitglied 2. Dessen offenes Ämtli erscheint beim Admin als «niemand / – entfallen» und lässt sich neu vergeben. Bei Mitglied 1 ist es nicht mehr sichtbar. Der Einladungscode ist automatisch neu, mit dem alten kann Mitglied 2 nicht mehr beitreten.
7. **Admin** erneuert den Code zusätzlich von Hand (mit Rückfrage). Auch der Code aus Schritt 6 funktioniert danach nicht mehr. Mitglied 2 tritt mit dem neuesten Code wieder bei, damit die WG für die nächsten Schritte drei Personen hat.
8. **Mitglied 1** ruft `/wg/loeschen/` direkt auf und erhält die Seite «Kein Zugriff».
9. Der Verlauf zeigt pro Woche, wer was erledigt hat, und pro Person «x von y erledigt».
10. **Admin** erfasst unter «Finanzen» eine Ausgabe «Znacht» über CHF 30.00, auf alle aufgeteilt. Bei drei Personen schuldet jedes Mitglied CHF 10.00. Ein Klick auf den Namen zeigt die einzelnen Posten.
11. Eine Ausgabe über CHF 10.00 auf drei Personen ergibt die Anteile 3.34 / 3.33 / 3.33.
12. **Mitglied 1** erfasst eine Zahlung über den ganzen geschuldeten Betrag an den Admin. Danach sind die beiden quitt. Löscht Mitglied 1 die Zahlung wieder, ist die Schuld wieder offen. Der Admin sieht bei dieser Zahlung keinen Löschen-Knopf.
13. Nur wer eine Ausgabe erfasst hat, sieht dort «Bearbeiten».
14. Unter «Einkauf» Milch und Brot hinzufügen, bei der Milch über den Stift die Menge ändern, dann beide als gekauft abhaken (mit Namen sichtbar) und «Einkauf als Ausgabe erfassen». Die Ausgabe «Einkauf: Milch, Brot» erscheint unter Finanzen, die Artikel verschwinden von der Liste.
