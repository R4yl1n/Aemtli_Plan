# Ämtli

Web-App für Wohngemeinschaften: Ämtliplan mit automatischer wöchentlicher Rotation, gemeinsame Ausgaben mit Saldo («wer schuldet wem») und Mitbewohner-Einladung per Code. Gebaut mit Django und SQLite.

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
