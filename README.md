# ChurchTools für Home Assistant

![ChurchTools-Symbol](custom_components/churchtools/brand/icon.png)

**Inoffizielle Community-Integration – kein offizielles Produkt von ChurchTools.**

[![Validate integration](https://github.com/chrisih/Ha_ChurchTools/actions/workflows/validate.yml/badge.svg)](https://github.com/chrisih/Ha_ChurchTools/actions/workflows/validate.yml)

ChurchTools-Kalender, persönliche Dienstplanung und Gottesdienst-Ablauf in Home Assistant. Dienstanfragen können über die Aufgabenliste in ChurchTools zugesagt werden; Termine werden nicht verändert.

**Version 0.2.7 – Beta.** Automatisierte Tests verwenden künstliche Beispieldaten. Die gemeinsame Kalenderansicht, die Dashboard-Karte und die Zusage aus Home Assistant müssen noch live geprüft werden.

## Installation über HACS / Marketplace

Ab Home Assistant 2026.11: **Einstellungen → Marketplace → Aus Link hinzufügen**. Für ältere Versionen mit HACS:

1. Öffne HACS in Home Assistant.
2. Wähle im Dreipunkt-Menü **Benutzerdefinierte Repositories**.
3. Trage `https://github.com/chrisih/Ha_ChurchTools` ein und wähle den Typ **Integration**.
4. Öffne **ChurchTools**, lade die Integration herunter und starte Home Assistant neu.
5. Gehe zu **Einstellungen → Geräte & Dienste → Integration hinzufügen → ChurchTools**.

Die Integration ist nicht automatisch im öffentlichen HACS-Katalog gelistet. Für die spätere Aufnahme sind weitere Prüfungen und ein GitHub-Release notwendig.

Alternativ kannst du zum Testen den Ordner `custom_components/churchtools` aus dem veröffentlichten Release in das gleichnamige Verzeichnis deiner Home-Assistant-Konfiguration kopieren und Home Assistant neu starten.

### ChurchTools verbinden

- **ChurchTools-URL:** HTTPS-Basisadresse deiner eigenen Instanz, z. B. `https://meine-gemeinde.church.tools/` (ohne `/api`).
- **Login-Token:** Persönlicher ChurchTools-Login-Token; die Integration ermittelt deine Personen-ID selbst über `GET /api/whoami`. In der API-Dokumentation deiner Instanz (`/api`) gibt es den Endpunkt `GET /persons/{id}/logintoken` für deinen eigenen Benutzer. Verwende nur die für die Abfragen erforderlichen Rechte.
- **Suchbegriff:** Standardmäßig `gottesdienst`. Der nächste nicht abgesagte Event, dessen Titel den Begriff enthält, liefert den Ablaufplan. Bei mehreren Gemeinden oder Gottesdienstformen kann ein genauerer Name nötig sein.

Den Token ausschließlich direkt in Home Assistant eingeben. Nicht in GitHub Issues, Commits, Screenshots oder Chats posten. Home Assistant speichert ihn in seinen Konfigurationseinträgen; behandle Konfigurationsdateien und Backups vertraulich.

## Entitäten

| Entität (deutscher Name) | Zustand | Attribute |
|---|---|---|
| ChurchTools Termine | Kalender | Kalendertermine und optional bestätigte persönliche Dienste |
| ChurchTools Dienste und Anfragen | Aufgabenliste | Bestätigte Dienste und offene persönliche Anfragen |
| ChurchTools Nächster Gottesdienst | Startzeit | `event`: Titel, Event-ID, UTC-Startzeit |
| ChurchTools Gottesdienst Ablauf | Anzahl der Programmpunkte | `items`: Reihenfolge, Titel, Typ, Start, Dauer in Sekunden/Minuten, Kennzeichnung vor dem Event |
| ChurchTools Meine Dienste | Anzahl bestätigter zukünftiger Dienste | `items`: Dienst, Event, Start, IDs, Status |
| ChurchTools Offene Dienstanfragen | Anzahl unbeantworteter zukünftiger Anfragen an dich | `items`: Dienst, Event, Start, IDs, Status |
| ChurchTools Mein nächster Dienst | Startzeit des nächsten bestätigten Dienstes | `next_assignment`: Dienst, Event, Start, IDs, Status |

| ChurchTools synchronisieren | Button | Manueller Abruf aller Bereiche |
| ChurchTools Letzte erfolgreiche Synchronisierung | Zeitstempel | Letzter vollständiger erfolgreicher Abruf |
| ChurchTools Letzte Dienst-Synchronisierung | Zeitstempel | Letzter erfolgreicher Abruf persönlicher Dienste |

Die konkreten Entity-IDs vergibt Home Assistant. Du findest sie unter **Einstellungen → Geräte & Dienste → ChurchTools → Entitäten**.

Die Aufgabenliste bezieht sich nur auf den angemeldeten Benutzer: bestätigt (`isAccepted=true`) oder offen (`isAccepted=false`), mit gültigen Anfragen und künftigem Start. Abgelehnte/ungültige Einträge zählen nicht dazu. Offene Anfragen sind **nicht** unbesetzte Dienste beliebiger Personen.

Die Aktualisierung erfolgt standardmäßig alle 15 Minuten (unter **Einstellungen → Geräte & Dienste → ChurchTools → Konfigurieren** zwischen 5 und 60 Minuten einstellbar). Der Kalender hält 30 vergangene und 90 kommende Tage im Cache; andere Zeiträume können direkt abgefragt werden. Die Auswahl des nächsten Gottesdienstes berücksichtigt die kommenden 90 Tage. Zeitstempel sind ISO-8601/UTC und werden von Home Assistant in der konfigurierten Zeitzone dargestellt.

Wenn ein Endpunkt keine Berechtigung besitzt oder ausfällt, wird die zugehörige Entität nicht verfügbar, statt einen irreführenden Wert von 0 anzuzeigen. Ein erfolgreicher Abruf einer leeren Liste ergibt 0. ChurchTools liefert nur Daten, auf die dein Benutzer Zugriff hat.

### Synchronisierung und Fehlerdiagnose

Über den Button **ChurchTools synchronisieren** wird ein Leseabruf des gemeinsamen Koordinators angestoßen (auch nach einem Fehlversuch). Der Zeitstempel der letzten vollständigen Synchronisierung ändert sich nur bei erfolgreichem Abruf aller relevanten Bereiche; ein fehlender Ablauf (404 bzw. kein nächster Event) ist kein Fehler. Der separate Dienst-Zeitstempel zeigt, wann Dienste erfolgreich gelesen und verarbeitet wurden, auch wenn ein anderer Bereich fehlschlägt. Zeitstempel gelten seit dem letzten Laden der Integration und beginnen nach einem Neustart bzw. Neuladen neu.

Unter **Einstellungen → Geräte & Dienste → ChurchTools → Dreipunkt-Menü → Diagnose herunterladen** kannst du eine Datei mit Abrufzeiten, festen Statuscodes und aggregierten Anzahlen exportieren. Auch die Zeitstempelsensoren zeigen diese Daten als Attribute.

- `services: ok` und `received: 0`: Die API lieferte eine leere Liste (abhängig von Benutzerrechten).
- `services: permission_denied`: fehlende Berechtigung.
- `services: unexpected_rows`: unerwartete Daten oder abweichende Personen-ID; Dienstsensoren werden nicht verfügbar statt 0 anzuzeigen.
- `malformed`, `other_person`, `past`, `invalid`, `duplicate`: aggregierte Gründe für übersprungene Datensätze.
- `confirmed` und `pending`: Anzahl normalisierter Dienste und persönlicher Anfragen.

Diagnosen enthalten keine Token, Serveradressen, Personen-IDs, Namen, Terminbeschreibungen oder Rohdaten. Die Daten werden nur lokal erzeugt. Bitte vor dem Teilen dennoch prüfen. Ausgehende Anfragen an andere Personen zählen bewusst nicht als eigene offene Anfragen.

### Gemeinsame Aufgabenliste

**ChurchTools Dienste und Anfragen** zeigt bestätigte Dienste mit `[OK]`, offene Anfragen mit `[?]`, chronologisch nach Startzeit. Der Zeitraum lässt sich unter **ChurchTools → Konfigurieren** auf 7, 30, 90 Tage oder alle zukünftigen Dienste einstellen. Die Sensoren bleiben davon unabhängig.

**Achtung:** Das Abhaken einer offenen Anfrage sagt diesen Dienst unmittelbar in ChurchTools zu und kann dort Benachrichtigungen auslösen. Danach erscheint er als `[OK]` erneut ohne Häkchen, weil der Dienst noch bevorsteht. Bestätigte Dienste können nicht abgehakt, umbenannt oder über die Liste abgesagt werden. Die Integration prüft vor dem Absenden erneut, dass die Anfrage noch dem angemeldeten Benutzer gehört und offen ist. Falls ein Fehler nach dem Absenden auftritt, prüfe den Status in ChurchTools, bevor du es erneut versuchst.

Die frühere Liste bestätigter Dienste wird weiterverwendet; die separaten Aufgabenlisten für offene Anfragen und den nächsten Dienst werden entfernt. Bei einem fehlgeschlagenen Dienstabruf wird die gemeinsame Liste nicht verfügbar statt unvollständig angezeigt.

#### Dashboard-Karte mit vollständigem Ablauf

Die optionale Karte zeigt den vollständigen Ablauf beim Aufklappen eines Eintrags. Die native Aufgaben-Seitenleiste bleibt unverändert. Die Integration lädt die JavaScript-Modul-Ressource nach Installation oder Update automatisch; sie muss nicht unter **Einstellungen → Dashboards → Ressourcen** eingetragen werden. Nach einem Neustart und Neuladen des Browsers genügt es, die Karte in einem Lovelace-Dashboard anzulegen.

Im Dashboard eine manuelle Karte hinzufügen und die tatsächliche Aufgabenlisten-Entity-ID eintragen:

```yaml
type: custom:churchtools-todo-card
entity: todo.churchtools_meine_dienste
title: Meine ChurchTools-Dienste
```

Die Entity-ID steht unter **Einstellungen → Geräte & Dienste → ChurchTools → Entitäten**. Offene Anfragen können nach einer Bestätigung per Häkchen zugesagt werden; bestätigte Dienste haben ein deaktiviertes Häkchen. Die Karte zeigt den Ablauf nur an und ändert ihn nicht.

Die Integration legt bewusst kein eigenes Lovelace-Speicherdashboard an. Dashboard-Struktur, Sichtbarkeit und Benutzerberechtigungen bleiben unter der Kontrolle von Home Assistant beziehungsweise des Administrators. So bleibt die bestehende Dashboard-Konfiguration auch bei Updates und beim Entfernen der Integration unangetastet. Falls die Karte nach einem Integrationsupdate nicht erscheint, den Browser neu laden.

### Gemeinsamer Kalender und Ablaufpläne

Der Kalender **ChurchTools Termine** zeigt alle lesbaren Termine und optional bestätigte persönliche Dienste. Unter **ChurchTools → Konfigurieren** lässt sich die Anzeige der Dienste ausschalten. Der bisherige separate Dienstkalender wird entfernt.

Kalendertermine zeigen Dienst und Veranstaltung, Start und – soweit von ChurchTools geliefert – Ende. Fehlt eine gültige Endzeit sowohl in der Dienstanfrage als auch in der Eventliste, wird eine Stunde als ausdrücklich gekennzeichneter Platzhalter angezeigt. Es werden nur zukünftige Dienste abgefragt; vergangene Dienste werden nicht archiviert.

Ein Dienst wird nur dann mit einem Kalendertermin zusammengeführt, wenn ChurchTools dessen Event über die Termin-ID und den konkreten Startzeitpunkt eindeutig zuordnet. Andernfalls bleiben beide Einträge sichtbar. Mehrere Dienste desselben Events stehen gemeinsam im Titel. Vorhandene Terminbeschreibung und Ablauf bleiben in den Details erhalten. Für jeden bestätigten Dienst mit Event-ID wird der Ablauf geladen und auch in der Aufgabenliste bereitgestellt (Darstellung abhängig vom HA-Frontend). Bei fehlendem Ablauf oder fehlender Berechtigung bleibt der Dienst sichtbar. Die Diagnose enthält nur aggregierte Statuswerte; es werden keine Ablaufdaten darin ausgegeben.

Kalenderbeschreibungen können interne Gottesdienstinformationen enthalten: Dashboard- und Kalenderzugriff entsprechend beschränken.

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

- Ausschließlich HTTPS; kein Redirect mit Login-Token. Nur Dienstzusagen verwenden einen schreibenden POST.
- Die Dienst- und Ablaufattribute werden auf die für das Dashboard benötigten Felder beschränkt. Keine Rohdaten von Personen, Notizen oder fremde Kontaktdaten.
- Kalenderbeschreibungen können personenbezogene Informationen enthalten. Dashboardzugriff und Recorder-Verlauf entsprechend absichern.
- Dienstanfragen können zugesagt, aber nicht abgesagt oder anderweitig geändert werden.
- Die Verfügbarkeit des Zugriffs und das Datenformat hängen von ChurchTools-Version und Benutzerrechten ab. Noch keine bestätigte Live-Kompatibilität für eine bestimmte Installation.

## Entwicklung

```sh
python -m pip install aiohttp
python -m compileall -q custom_components
python -m unittest discover -s tests -v
```

GitHub Actions führen die Tests sowie HACS- und Home-Assistant-Validierung aus (soweit der jeweilige Dienst die Repository-Voraussetzungen erfüllt).

Verwendete REST-Endpunkte: lesend `/whoami`, `/calendars`, `/calendars/appointments`, `/events`, `/events/{eventId}`, `/events/{eventId}/agenda`, `/persons/{personId}/servicerequests`; schreibend ausschließlich `POST /events/{eventId}/servicerequests/{requestId}/accept`.

Referenzen:

- [ChurchTools API-Dokumentation](https://churchtools.academy/de/help/system-einstellungen/api/api-dokumentation/)
- [ChurchTools-API-Referenz und öffentlich dokumentierte Antwortstrukturen](https://github.com/churchtools-api/churchtools-api)
- [HACS: benutzerdefinierte Repositories](https://www.hacs.dev/docs/faq/custom_repositories/)

## Markenhinweis

Der eigene Quellcode und die Dokumentation stehen unter der [MIT-Lizenz](LICENSE). Das ChurchTools-Symbol ist davon ausdrücklich ausgenommen (siehe [NOTICE.md](NOTICE.md)).

Das ChurchTools-Symbol stammt aus dem [Logo der offiziellen Website](https://church.tools/wp-content/uploads/2022/04/churchtools_logo.png) und kennzeichnet ausschließlich die integrierte Plattform. Die Rechte verbleiben bei ChurchTools Innovations GmbH; das Symbol ist nicht Bestandteil der MIT-Lizenz dieses Projekts. Beachte die [Nutzungshinweise von ChurchTools](https://church.tools/de/presse/). Diese Integration ist nicht mit ChurchTools verbunden oder von ChurchTools offiziell unterstützt.

Die geplanten [GitHub-Repository-Metadaten](docs/repository-metadata.md) sind separat dokumentiert.
