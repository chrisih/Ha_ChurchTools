# ChurchTools für Home Assistant

Experimentelle, **lesende** HACS-Custom-Integration. Die Entwicklung erfolgt derzeit im Branch `feature/churchtools-home-assistant-v0`.

## Einrichtung

1. In Home Assistant den **Marketplace / HACS** öffnen und das Repository `chrisih/Ha_ChurchTools` als benutzerdefiniertes **Integration**-Repository eintragen.
2. **Wichtig:** HACS installiert normalerweise den Standardbranch. Dieser Entwicklungsbranch ist noch **nicht** für die Marketplace-Installation freigegeben. Zum Testen die Dateien unter `custom_components/churchtools` manuell in das gleichnamige Home-Assistant-Konfigurationsverzeichnis kopieren.
3. Home Assistant neu starten.
4. **Einstellungen → Geräte & Dienste → Integration hinzufügen → ChurchTools**.
5. Als URL `https://elkw5517.krz.tools/` und einen selbst erstellten ChurchTools-Login-Token eingeben.

**Keinen Token in GitHub Issues, Commits oder Chats veröffentlichen.**

## Version 0.1.0 (Prototyp)

- Kalender-Entität mit ChurchTools-Terminen der nächsten 90 Tage
- Sensor für den nächsten Gottesdienst (über konfigurierbares Suchwort im Eventnamen)
- Sensor mit dem Gottesdienst-Ablauf als Attribut, wenn `GET /api/events/{id}/agenda` zugänglich ist
- Aktualisierung alle 15 Minuten, Einrichtung über den UI-Dialog

### Noch offen

- **Meine zugewiesenen Aufgaben** und **offene Aufgaben**: Nicht implementiert. Vor einer Umsetzung müssen die konkrete ChurchTools-Aufgabenquelle, API-Endpunkte und Berechtigungen geprüft werden.
- Ein eventuell abweichendes Datenformat der eigenen ChurchTools-Instanz ist noch nicht live getestet.
- Für den Gottesdienst-Ablauf sind Event-Name und Zugriffsrechte relevant. Der Sensor stellt die originale API-Antwort bereit; Aufbereitung in einzelne Programmpunkte folgt.
- Kalenderabfrage wird derzeit nur alle 15 Minuten synchronisiert und hält die nächsten 90 Tage vor.
- Noch keine automatische Testsuite, kein Marketplace-Release.

## Sicherheit

Die Integration verwendet nur HTTPS, folgt keinen API-Redirects und sendet den Login-Token ausschließlich als Authorization-Header an die konfigurierte ChurchTools-Instanz. Nur Daten, auf die der Token Zugriff hat, sind sichtbar.

## API-Referenzen

- [ChurchTools API](https://churchtools.academy/en/help/system-settings/api-en/overview-api/)
- [Dokumentation auf der eigenen Instanz](https://elkw5517.krz.tools/api)
- [Repository](https://github.com/chrisih/Ha_ChurchTools)
