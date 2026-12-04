# Xelavie Burner

- Deutschsprachige native Docker-WebUI für Unraid. Keine VNC-Oberfläche und keine Demonstrationsdaten in der Anwendung.
- Dieses Repository und GHCR-Paket sind auf ausdrücklichen Nutzerwunsch öffentlich. Keine Zugangsdaten, privaten Encoder-Dateien oder lokalen Serverinformationen veröffentlichen.
- Original-Logo und freigegebenes Banner verwenden. Themes zum Encoder konsistent halten.
- Nightly-Versionen: `0.1.0-nightly.JJJJMMTT.N`, Datum Europe/Berlin, Nummer ab 1. Nie bestehende feste Tags/Versionen überschreiben. GitHub-Pre-release und GHCR-Versions- plus `nightly`-Tag müssen denselben geprüften Quellstand abbilden.
- Keine Geräte automatisch beschreiben, keine Unraid-Container automatisch installieren oder neu starten. Physische Hardwaretests erfordern ausdrücklich ausgewählte Testmedien.
- USB-Schutzprüfung vor jedem destruktiven Schritt erhalten: explizite Geräte und Seriennummern, Host-Mounts/Swap, Identität, verfügbare Partition, Bestätigung und ablaufender Plan. Keine Shell-Interpolation aus Benutzereingaben.
- Vor Veröffentlichung: Python-Tests, JS-Syntax, Containerbau, Container-Smoke-Test. README, CHANGELOG, Release-Notizen, TESTSTATUS und VERSION aktuell halten. Ungeprüfte Hardware ausdrücklich kennzeichnen.
