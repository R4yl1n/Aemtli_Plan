# Ämtli

Web-App für Wohngemeinschaften: Ämtliplan mit automatischer wöchentlicher Rotation, gemeinsame Ausgaben mit Saldo («wer schuldet wem») und Mitbewohner-Einladung per Code. Gebaut mit Django und SQLite.

## Stand

| Feature | Stand |
|---|---|
| Registrierung, Login, Logout | umgesetzt |
| **F1** WG erstellen, beitreten (Code oder Einladungslink), umbenennen, Mitglieder verwalten, verlassen, löschen | umgesetzt (US-F1-01 bis US-F1-08) |
| **F2** Ämtliplan mit wöchentlicher Rotation, Abhaken, Verlauf der letzten 4 Wochen, Umteilen durch Admins | umgesetzt (US-F2-01 bis US-F2-06) |
| **F3** Gemeinsame Ausgaben und Saldo | offen |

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
3. **Admin** erfasst unter «Ämtli verwalten» drei Ämtli. Im Ämtliplan hat jede Person eines.
4. **Mitglied 1** hakt sein Ämtli ab und sieht «✓ erledigt». Ein fremdes Ämtli kann es nicht abhaken.
5. **Admin** teilt ein offenes Ämtli um. Die neue Person sieht es unter «Meine Ämtli».
6. **Admin** entfernt Mitglied 2. Dessen offenes Ämtli erscheint beim Admin als «niemand / – entfallen» und lässt sich neu vergeben. Bei Mitglied 1 ist es nicht mehr sichtbar.
7. **Admin** erneuert den Code (mit Rückfrage). Der alte Code funktioniert danach nicht mehr.
8. **Mitglied 1** ruft `/wg/loeschen/` direkt auf und erhält die Seite «Kein Zugriff».
9. Der Verlauf zeigt pro Woche, wer was erledigt hat, und pro Person «x von y erledigt».
