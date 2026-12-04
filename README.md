<p align="center"><img src="docs/assets/xelavie-burner-banner.png" alt="Xelavie Burner — DVD, Blu-ray und USB" width="100%"></p>

# Xelavie Burner

Eine native Weboberfläche für ISO-Dateien auf DVD/Blu-ray und USB-Sticks. Entwickelt für Docker auf Unraid, im Stil des Xelavie Encoders. Kein VNC erforderlich.

**Aktuelle Nightly:** [0.1.0-nightly.20261204.1 · 04.12.2026](https://github.com/Xelator23/xelavie-burner/releases/tag/v0.1.0-nightly.20261204.1)

```text
ghcr.io/xelator23/xelavie-burner:nightly
ghcr.io/xelator23/xelavie-burner:0.1.0-nightly.20261204.1
```

Repository und Container-Image sind öffentlich. `nightly` folgt neuen veröffentlichten Nightlies; das vollständige Versionstag bezeichnet genau diese Ausgabe.

## Funktionen

- ISO-Auswahl aus einem eingebundenen Ordner; SHA-256 berechnen und optional mit einer Hersteller-Prüfsumme vergleichen.
- DVD/Blu-ray: leere DVD±R/DL und BD-R mit ISO beschreiben, automatische Geschwindigkeit oder vom Laufwerk gemeldete Geschwindigkeit, vollständiger Vergleich der geschriebenen ISO-Daten, optional auswerfen.
- Mehrere optische Kopien mit ausdrücklicher Fortsetzung nach jedem Rohlingwechsel.
- Windows-USB: UEFI-Installationsmedium mit FAT32; eine große `install.wim` wird in `.swm`-Dateien aufgeteilt.
- Daten-USB: ISO-Inhalt auf exFAT, beispielsweise für Office- oder andere Programmdateien. Dieser Modus erstellt kein startfähiges Installationsmedium.
- Fortschritt, Werkzeugprotokoll, dauerhafter Verlauf und Protokolldownload. Ein Auftrag läuft beim Schließen des Browsers weiter.
- Zehn Themes des Encoders, einstellbare Glasstärke, freigegebenes Burner-Banner und Versionsanzeige mit Datum.

Wiederbeschreibbare RW-/RE-/RAM-Medien werden in dieser Version abgewiesen, damit vorhandene Daten nicht stillschweigend überschrieben werden. Die erste Nightly unterstützt keine Audio-CD-Erstellung, Video-DVD-Konvertierung, Linux-Hybrid-USB-Abbilder oder Legacy-BIOS-Windows-Sticks. Sie verändert keine ISO-Datei. Ein Container-Neustart beendet einen laufenden Auftrag; beim nächsten Start wird er als unterbrochen angezeigt und nicht automatisch erneut geschrieben.

## Unraid

Das [Unraid-Template](unraid/my-xelavie-burner.xml) enthält das öffentliche Image, Host-Port 8788, `/isos`, `/data` und ein optisches Laufwerk. Das Template unter `/boot/config/plugins/dockerMan/templates-user/my-xelavie-burner.xml` speichern und unter **Docker → Add Container → Template** auswählen. Quelle: [XML herunterladen](https://raw.githubusercontent.com/Xelator23/xelavie-burner/main/unraid/my-xelavie-burner.xml).

1. `/mnt/user/isos` als `/isos` **nur lesbar** einbinden. Andere ISO-Ordner sind möglich.
2. `/mnt/user/appdata/xelavie-burner` als `/data` einbinden. Dort liegen Verlauf, Protokolle und temporäre USB-Dateien.
3. Das optische Gerät durchreichen, standardmäßig `/dev/sr0`, und `OPTICAL_DEVICES=/dev/sr0` setzen. Mehrere Laufwerke als durch Kommas getrennte Liste.
4. WebUI über `http://UNRAID-IP:8788` öffnen. Den Host-Port bei Konflikten ändern.

USB benötigt zusätzliche gezielte Freigaben; siehe [USB auf Unraid einrichten](docs/USB.md). Ohne diese Einstellungen bleibt die DVD/Blu-ray-Funktion verwendbar. Das Standardtemplate verwendet keinen privilegierten Container und bindet nicht das gesamte `/dev` ein.

## Docker

```sh
docker run -d --name xelavie-burner \
  --restart unless-stopped --stop-timeout 3600 \
  -p 8080:8080 \
  -e TZ=Europe/Berlin \
  -e OPTICAL_DEVICES=/dev/sr0 \
  --device /dev/sr0:/dev/sr0 \
  -v /mnt/user/isos:/isos:ro \
  -v /mnt/user/appdata/xelavie-burner:/data \
  ghcr.io/xelator23/xelavie-burner:nightly
```

`AUTH_USER` und `AUTH_PASSWORD` aktivieren gemeinsam eine Anmeldung. Bei Zugriff über einen DNS-Namen diesen in `ALLOWED_HOSTS` eintragen; mehrere Namen durch Kommas trennen, ohne Protokoll und Port. Private IP-Adressen und `localhost` funktionieren direkt. Für einen Reverse Proxy müssen Host- und Origin-Header erhalten bleiben. Die WebUI ist für das eigene Netz vorgesehen; externer Zugriff benötigt einen HTTPS-Proxy mit Anmeldung. Passwörter gehören in lokale Container-Einstellungen, nicht ins Repository.

## Ablauf

ISO auswählen und prüfen lassen, Ziel bestimmen, Optionen wählen, den serverseitig geprüften Auftrag ansehen und bestätigen. USB verlangt eine Bestätigung mit der Seriennummer des ausgewählten Geräts und löscht dessen Inhalt. Gemountete Datenträger, fehlende Seriennummern und nicht explizit freigegebene Geräte werden abgewiesen. Die Geräteeigenschaften und Quelldatei werden vor dem Schreiben erneut geprüft.

Eine Prüfsumme bestätigt die Übereinstimmung mit einem Vergleichswert, nicht die Vertrauenswürdigkeit einer heruntergeladenen Datei. Eine erfolgreiche optische Prüfung bestätigt die geschriebenen ISO-Bytes. Bei USB werden die erzeugten Dateien geprüft; nach einer WIM-Aufteilung kann der Stick nicht Byte für Byte mit der ISO identisch sein.

## Entwickeln und prüfen

```sh
python -m unittest discover -s tests -v
node --check app/static/app.js
docker build -t xelavie-burner:local .
docker run --rm --network none --entrypoint python xelavie-burner:local /opt/burner/scripts/container_smoke.py
```

Die Anwendung verwendet Python-Standardbibliotheken. Linux-Werkzeuge werden im Dockerfile installiert. Lokaler Start ohne Geräte ist möglich mit `ISO_ROOT`, `DATA_ROOT`, `PORT` und `python -m app.server`; die Geräteliste bleibt dann leer.

Automatisierte Tests verwenden keine echten Brenner oder USB-Ziele. **Ein physischer Brenn-, USB-Schreib- oder Boot-Test steht für diese erste Nightly noch aus.** Details: [Teststatus](TESTSTATUS.md), [Änderungen](CHANGELOG.md), [Release-Notizen](docs/releases/0.1.0-nightly.20261204.1.md).

## Versionierung und Veröffentlichung

Format: `0.1.0-nightly.JJJJMMTT.N`, Tagesdatum in Europe/Berlin, laufende Nummer ab 1. Eine vergebene Version wird nicht ersetzt. GitHub-Releases sind Vorabversionen; Versionsnummer, Datum und Git-Revision erscheinen in der Anwendung und den Image-Metadaten. Der Release-Workflow prüft den veröffentlichten Quellstand, baut und testet das Image, veröffentlicht das feste Tag und erst danach den Kanal `nightly`.

## Lizenz und Werkzeuge

Der Anwendungscode steht unter [MIT](LICENSE). Xelavie-Name, Logo und Banner sind gesonderte Projektkennzeichen; die Code-Lizenz gewährt keine Markenrechte. Externe Programme behalten ihre jeweiligen Lizenzen und Hinweise unter `/usr/share/doc` im Image. Die Quellen der Debian-Pakete sind über [Debian Sources](https://sources.debian.org/) verfügbar.

Verwendete Werkzeuge: [GNU xorriso](https://www.gnu.org/software/xorriso/), [dvd+rw-tools](https://fy.chalmers.se/~appro/linux/DVD+RW/), [wimlib](https://wimlib.net/), [7-Zip](https://www.7-zip.org/), [util-linux](https://github.com/util-linux/util-linux), [dosfstools](https://github.com/dosfstools/dosfstools) und [exfatprogs](https://github.com/exfatprogs/exfatprogs).
