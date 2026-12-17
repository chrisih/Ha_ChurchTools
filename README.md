# ChurchTools für Home Assistant

![ChurchTools-Symbol](custom_components/churchtools/brand/icon.png)

**Inoffizielle Community-Integration – kein offizielles Produkt von ChurchTools.**

[![Validate integration](https://github.com/chrisih/Ha_ChurchTools/actions/workflows/validate.yml/badge.svg)](https://github.com/chrisih/Ha_ChurchTools/actions/workflows/validate.yml)

ChurchTools-Kalender, persönliche Dienstplanung und Gottesdienst-Ablauf in Home Assistant. Die Integration liest Daten aus deiner ChurchTools-Instanz und nimmt **keine Änderungen** an Diensten oder Terminen vor.

**Version 0.2.0 – experimentelle Testversion.** Die API-Datenmodelle wurden anhand dokumentierter REST-Antworten geprüft. Automatisierte Tests verwenden künstliche Beispieldaten. Ein echter Verbindungstest mit einer ChurchTools-Instanz und eine vollständige Home-Assistant-Laufzeitprüfung stehen noch aus.

## Installation über HACS / Marketplace

Solange die Integration nur im Entwicklungsbranch oder Pull Request liegt, ist sie begrenzt manuell testbar. Sobald sie im Standardbranch liegt:

1. Öffne HACS in Home Assistant.
2. Wähle im Dreipunkt-Menü **Benutzerdefinierte Repositories**.
3. Trage `https://github.com/chrisih/Ha_ChurchTools` ein und wähle den Typ **Integration**.
4. Öffne **ChurchTools**, lade die Integration herunter und starte Home Assistant neu.
5. Gehe zu **Einstellungen → Geräte & Dienste → Integration hinzufügen → ChurchTools**.

Die Integration ist nicht automatisch im öffentlichen HACS-Katalog gelistet. Für die spätere Aufnahme sind weitere Prüfungen und ein GitHub-Release notwendig.

Alternativ kannst du zum Testen den Ordner `custom_components/churchtools` aus dem Entwicklungsbranch in das gleichnamige Verzeichnis deiner Home-Assistant-Konfiguration kopieren und Home Assistant neu starten.

### ChurchTools verbinden

- **ChurchTools-URL:** HTTPS-Basisadresse deiner eigenen Instanz, z. B. `https://meine-gemeinde.church.tools/` (ohne `/api`).
- **Login-Token:** Persönlicher ChurchTools-Login-Token; die Integration ermittelt deine Personen-ID selbst über `GET /api/whoami`. In der API-Dokumentation deiner Instanz (`/api`) gibt es den Endpunkt `GET /persons/{id}/logintoken` für deinen eigenen Benutzer. Verwende nur die für die Abfragen erforderlichen Rechte.
- **Suchbegriff:** Standardmäßig `gottesdienst`. Der nächste nicht abgesagte Event, dessen Titel den Begriff enthält, liefert den Ablaufplan. Bei mehreren Gemeinden oder Gottesdienstformen kann ein genauerer Name nötig sein.

Den Token ausschließlich direkt in Home Assistant eingeben. Nicht in GitHub Issues, Commits, Screenshots oder Chats posten. Home Assistant speichert ihn in seinen Konfigurationseinträgen; behandle Konfigurationsdateien und Backups vertraulich.

## Entitäten

| Entität (deutscher Name) | Zustand | Attribute |
|---|---|---|
| ChurchTools Termine | Kalender | Kalendertermine, inkl. Serien und ganztägiger Termine |
| ChurchTools Nächster Gottesdienst | Startzeit | `event`: Titel, Event-ID, UTC-Startzeit |
| ChurchTools Gottesdienst Ablauf | Anzahl der Programmpunkte | `items`: Reihenfolge, Titel, Typ, Start, Dauer in Sekunden/Minuten, Kennzeichnung vor dem Event |
| ChurchTools Meine Dienste | Anzahl bestätigter zukünftiger Dienste | `items`: Dienst, Event, Start, IDs, Status |
| ChurchTools Offene Dienstanfragen | Anzahl unbeantworteter zukünftiger Anfragen an dich | `items`: Dienst, Event, Start, IDs, Status |
| ChurchTools Mein nächster Dienst | Startzeit des nächsten bestätigten Dienstes | `next_assignment`: Dienst, Event, Start, IDs, Status |

Die konkreten Entity-IDs vergibt Home Assistant. Du findest sie unter **Einstellungen → Geräte & Dienste → ChurchTools → Entitäten**.

Die zwei Dienstlisten beziehen sich nur auf den angemeldeten Benutzer: bestätigt (`isAccepted=true`) oder offen (`isAccepted=false`), mit gültigen Anfragen und künftigem Start. Abgelehnte/ungültige Einträge zählen nicht dazu. Offene Anfragen sind **nicht** unbesetzte Dienste beliebiger Personen.

Die Aktualisierung erfolgt alle 15 Minuten. Der Kalender hält 30 vergangene und 90 kommende Tage im Cache; andere Zeiträume können direkt abgefragt werden. Die Auswahl des nächsten Gottesdienstes berücksichtigt die kommenden 90 Tage. Zeitstempel sind ISO-8601/UTC und werden von Home Assistant in der konfigurierten Zeitzone dargestellt.

Wenn ein Endpunkt keine Berechtigung besitzt oder ausfällt, wird die zugehörige Entität nicht verfügbar, statt einen irreführenden Wert von 0 anzuzeigen. Ein erfolgreicher Abruf einer leeren Liste ergibt 0. ChurchTools liefert nur Daten, auf die dein Benutzer Zugriff hat.

### Beispiel-Dashboard

Die normalen Kalender- und Entitätenkarten von Home Assistant reichen für den Einstieg. Für den Ablauf eignet sich eine Markdown-Karte. Ersetze die beispielhafte Entity-ID durch deine tatsächliche ID:

```yaml
type: markdown
title: Nächster Gottesdienst – Ablauf
content: |
  {% set items = state_attr('sensor.churchtools_gottesdienst_ablauf', 'items') or [] %}
  {% for item in items %}
  {{ item.position }}. **{{ item.title }}**
  {% if item.start %}{{ as_timestamp(item.start) | timestamp_custom('%H:%M', true) }}{% endif %}
  {% if item.duration_minutes is not none %} · {{ item.duration_minutes }} min{% endif %}
  {% else %}
  Kein Ablauf verfügbar.
  {% endfor %}
```

Für eine Übersicht der eigenen Dienste und Dienstanfragen:

```yaml
type: markdown
title: Meine offenen Dienstanfragen
content: |
  {% set items = state_attr('sensor.churchtools_offene_dienstanfragen', 'items') or [] %}
  {% for item in items %}
  - **{{ item.service }}** – {{ item.event }}, {{ as_timestamp(item.start) | timestamp_custom('%d.%m. %H:%M', true) }}
  {% else %}
  Keine Anfragen vorhanden oder Daten nicht verfügbar.
  {% endfor %}
```

### Datenschutz und Einschränkungen

- Ausschließlich HTTPS und GET-Anfragen; kein Redirect mit Login-Token.
- Die Dienst- und Ablaufattribute werden auf die für das Dashboard benötigten Felder beschränkt. Keine Rohdaten von Personen, Notizen oder fremde Kontaktdaten.
- Kalenderbeschreibungen können personenbezogene Informationen enthalten. Dashboardzugriff und Recorder-Verlauf entsprechend absichern.
- Keine Zusage, Absage oder Änderung von Diensten in Home Assistant. Für diese Aktionen ChurchTools nutzen.
- Die Verfügbarkeit des Zugriffs und das Datenformat hängen von ChurchTools-Version und Benutzerrechten ab. Noch keine bestätigte Live-Kompatibilität für eine bestimmte Installation.

## Entwicklung

```sh
python -m pip install aiohttp
python -m compileall -q custom_components
python -m unittest discover -s tests -v
```

GitHub Actions führen die Tests sowie HACS- und Home-Assistant-Validierung aus (soweit der jeweilige Dienst die Repository-Voraussetzungen erfüllt).

Verwendete lesende REST-Endpunkte: `/whoami`, `/calendars`, `/calendars/appointments`, `/events`, `/events/{eventId}/agenda`, `/persons/{personId}/servicerequests`.

Referenzen:

- [ChurchTools API-Dokumentation](https://churchtools.academy/de/help/system-einstellungen/api/api-dokumentation/)
- [ChurchTools-API-Referenz und öffentlich dokumentierte Antwortstrukturen](https://github.com/churchtools-api/churchtools-api)
- [HACS: benutzerdefinierte Repositories](https://www.hacs.dev/docs/faq/custom_repositories/)

## Markenhinweis

Der eigene Quellcode und die Dokumentation stehen unter der [MIT-Lizenz](LICENSE). Das ChurchTools-Symbol ist davon ausdrücklich ausgenommen (siehe [NOTICE.md](NOTICE.md)).

Das ChurchTools-Symbol stammt aus dem [Logo der offiziellen Website](https://church.tools/wp-content/uploads/2022/04/churchtools_logo.png) und kennzeichnet ausschließlich die integrierte Plattform. Die Rechte verbleiben bei ChurchTools Innovations GmbH; das Symbol ist nicht Bestandteil der MIT-Lizenz dieses Projekts. Beachte die [Nutzungshinweise von ChurchTools](https://church.tools/de/presse/). Diese Integration ist nicht mit ChurchTools verbunden oder von ChurchTools offiziell unterstützt.

Die geplanten [GitHub-Repository-Metadaten](docs/repository-metadata.md) sind separat dokumentiert.
