# USB auf Unraid einrichten

Die USB-Funktion dieser ersten Nightly benötigt Unraid-Metadaten und gezielt freigegebene Geräte. DVD/Blu-ray funktioniert unabhängig davon. Es wird niemals automatisch ein gefundener Stick formatiert.

## Gerät auswählen

In Unraid mit `lsblk -o NAME,MODEL,SERIAL,SIZE,TRAN,FSTYPE,LABEL,MOUNTPOINTS` die Geräte anzeigen lassen. Den gewünschten **entbehrlichen USB-Stick** anhand von Modell, Größe und Seriennummer bestimmen. Die Gerätenamen können nach einem Neustart anders sein; deshalb werden zusätzlich Seriennummer und Geräteidentität geprüft.

In den folgenden Beispielen sind `/dev/sdX` und `DEINE-STICK-SERIENNUMMER` Platzhalter. Keine Array-, Pool- oder Unraid-Boot-Geräte auswählen. Der Stick und alle seine Partitionen müssen auf dem Host ausgehängt sein. Der Brenner hängt Host-Datenträger nicht selbst aus.

Die erste Nightly setzt eine bereits vorhandene erste Partition voraus: `/dev/sdX1` muss existieren. Dadurch lassen sich die Rechte für Datenträger und Zielpartition prüfen, bevor etwas gelöscht wird. Ein völlig unpartitionierter Stick wird mit einer Erklärung abgewiesen. Die vorhandenen Daten und die Partitionierung werden beim bestätigten Auftrag vollständig ersetzt.

## Zusätzliche Container-Einstellungen

| Einstellung | Wert |
| --- | --- |
| Gerät | `/dev/sdX` → `/dev/sdX` |
| Gerät | `/dev/sdX1` → `/dev/sdX1` |
| Variable `USB_DEVICES` | `/dev/sdX` |
| Variable `USB_SERIALS` | `DEINE-STICK-SERIENNUMMER` |
| Pfad, nur lesbar | `/proc/1/mountinfo` → `/host/mountinfo` |
| Pfad, nur lesbar | `/proc/swaps` → `/host/swaps` |
| Pfad, nur lesbar | `/var/local/emhttp` → `/host/emhttp` |
| Variable `HOST_MOUNTINFO` | `/host/mountinfo` |
| Variable `HOST_SWAPS` | `/host/swaps` |
| Variable `HOST_DISKS_INI` | `/host/emhttp/disks.ini` |
| Extra Parameters | `--cap-add=SYS_ADMIN` |

`SYS_ADMIN` wird für das Einhängen der expliziten Zielpartition benötigt. Der Dienst testet die Mount-Berechtigung zunächst mit einem temporären Dateisystem. Auf einem Host mit zusätzlichem AppArmor-Schutz muss dessen Profil dieses Mounten erlauben; ein solches Problem wird vor dem Partitionieren gemeldet. Unraid benötigt normalerweise kein separates AppArmor-Profil. Der Container muss nicht pauschal privilegiert werden.

Das komplette Verzeichnis `/var/local/emhttp` wird nur lesbar eingebunden, damit neu geschriebene `disks.ini`-Dateien sichtbar bleiben. Zugeordnete Array- und Pool-Geräte bleiben dadurch auch bei gestopptem Array gesperrt. Fehlende oder unlesbare Schutzinformationen sperren USB.

Mehrere erlaubte USB-Geräte und Seriennummern können jeweils durch Kommas getrennt angegeben werden. Jedes Gerät und seine erste Partition müssen zusätzlich durchgereicht werden. Nicht das gesamte Host-Verzeichnis `/dev` einbinden.

## Schreibmodi

**Windows für UEFI:** Wird bei passenden Windows-Installationsdateien angeboten. Erzeugt GPT mit einer FAT32-Systempartition, kopiert die ISO-Inhalte und teilt eine zu große `sources/install.wim` mit wimlib in `.swm`-Dateien auf. Andere Dateien über der FAT32-Grenze werden vor dem Schreiben abgewiesen. Die Firmware-Architektur muss zur Windows-ISO passen; Legacy-BIOS wird in dieser Version nicht eingerichtet.

**Daten auf exFAT:** Extrahiert Programm- und andere ISO-Dateien auf den Stick. Beispielsweise lässt sich ein Installationsprogramm danach vom Stick starten. Dieser Modus erstellt kein bootfähiges Windows- oder Linux-Installationsmedium.

Vor dem Start zeigt die WebUI Quelle, Ziel und Löschhinweis. Die angezeigte Bestätigung mit der Seriennummer muss exakt eingegeben werden. Ein Plan gilt fünf Minuten und kann nur einmal gestartet werden. Ein geändertes Ziel oder eine veränderte Quelldatei erfordert einen neuen Plan.

## Platzbedarf und Abschluss

Im `/data`-Ordner wird zunächst eine geprüfte ISO-Arbeitskopie angelegt. Für USB werden zusätzlich die extrahierten Dateien und gegebenenfalls geteilte Windows-Abbilder vorbereitet. Als Richtwert mindestens **ISO-Größe plus zweimal entpackter Inhalt** frei halten. Die Vorbereitung läuft vor dem Löschen des Sticks.

Die Prüfung liest die fertigen Dateien nach Synchronisierung und erneutem Einhängen zurück und vergleicht SHA-256. Der Stick wird abschließend ausgehängt. „Auswerfen“ fordert zusätzlich das Laufwerk zum Auswerfen auf; manche USB-Bridges unterstützen diesen Befehl nicht. Ein solcher Fehler wird angezeigt. Erst nach Abschluss beziehungsweise sicherem Aushängen entfernen.

Während eines Schreibvorgangs den Container und den Unraid-Server weiterlaufen lassen. Ein Browser kann geschlossen werden; Container-Neustarts unterbrechen dagegen den Auftrag. Unvollständige Medien werden nicht automatisch erneut beschrieben.

**Teststatus:** Die Schutzprüfungen und Befehlsabläufe sind automatisiert geprüft. Physisches Schreiben und Booten mit realen Windows-/Office-ISOs sind für diese erste Nightly noch nicht verifiziert.
