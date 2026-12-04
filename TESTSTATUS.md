# Teststatus — 0.1.0-nightly.20261204.1

Stand: 04.12.2026. Maßgeblich für den veröffentlichten Quellstand sind die [GitHub-Actions-Läufe](https://github.com/Xelator23/xelavie-burner/actions).

## Lokal geprüft

- 55 Python-Testfälle: 54 erfolgreich; der zusätzliche Linux-Werkzeugtest wird unter Windows ausgelassen und im Docker-Test ausgeführt.
- Schutzprüfungen für Quelle, SHA-256, abgelaufene/einmalige Bestätigungen, Geräteidentität, belegte und zugeordnete Unraid-Datenträger, USB-Seriennummern, fehlende Partitionen und Wiederanlauf.
- Befehlsablauf für optisches Schreiben und USB-Vorbereitung/Formatierung/Kopie/Prüfung mit simulierten Werkzeugen. Kein echter Zieldatenträger wird dabei beschrieben.
- Ausnahmepfade: fehlerhafte Extraktion vor Partitionierung, Schreibwerkzeug bleibt bei Protokollfehlern gesperrt, kein rekursives Löschen eines noch gemounteten Zielpfads.
- HTTP-API mit Authentifizierung, Origin/CSRF, Hostprüfung, Größenlimits, Asset-Routen, MIME-Typen und Protokolldownload.
- JavaScript-Syntax und XML-Template.
- Browser-Regressionsprüfung mit API-Fixtures: Hash-Sperre, Planabbruch/-ablauf, exakte USB-Bestätigung, Auftragssperre, erneute Verbindung, nächste Disc, Verbindungsverlust, Verlauf, zehn Themes, HTML-Escaping und mobile Ansicht.
- Zusätzlicher Browsertest gegen den tatsächlich gestarteten Server: echte API, leere Geräte-/Dateiliste, gesperrter Schreibstart, ausgelieferte Skripte und Styles sowie Desktop-/Mobilansicht.

## Linux-/Container-Prüfung in CI

Der Workflow führt dieselben Python-Tests im gebauten Linux-Image aus. Zusätzlich erzeugt er mit xorriso eine echte kleine ISO, liest deren Inhaltsverzeichnis, prüft SHA-256 und extrahiert Dateien einzeln mit 7-Zip. Der Container-Smoke-Test startet die Anwendung ohne freigegebene Geräte und prüft die HTTP-API und die Ablehnung eines nicht erlaubten USB-Ziels. Erst nach erfolgreichem Build und Smoke-Test veröffentlicht der Release-Workflow das Image.

Die Veröffentlichung prüft Version, Release-Tag, Quellrevision, öffentliche Sichtbarkeit und gleiche Registry-Prüfsummen für das feste Versionstag und `nightly`.

## Noch nicht mit Hardware geprüft

- Schreiben und Zurücklesen echter DVD-/Blu-ray-Rohlinge, Laufwerksgeschwindigkeiten, Auswerfen und Kopienwechsel.
- Tatsächliches Partitionieren, Formatieren und Schreiben eines USB-Sticks auf Unraid.
- Start eines mit dieser Nightly erzeugten Windows-UEFI-Installationssticks.
- Große reale Windows-ISOs mit geteilter `install.wim` und konkrete USB-Bridges.

Diese Grenzen stehen auch in den Release-Notizen. Erfolgreiche Tests mit simulierten Geräten ersetzen keinen physischen Hardwaretest.

## Browser-Test reproduzieren

Playwright in einer separaten Entwicklungsumgebung installieren und `node tests/browser.cjs` ausführen. `PLAYWRIGHT_MODULE` kann den Modulpfad und `CHROME_PATH` ein vorhandenes Chrome angeben. Ohne `TEST_BASE_URL` startet der Test einen lokalen Assetserver. Auch bei gesetzter Test-URL werden sämtliche `/api/`-Anfragen abgefangen; der Test schreibt nie auf Hardware. `TEST_SCREENSHOTS` legt optional einen Screenshot-Ordner fest.
