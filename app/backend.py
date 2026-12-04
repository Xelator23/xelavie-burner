"""Hardware/job engine. All writing is confined to explicitly configured devices.

No shell strings, automatic formatting of optical media, or implicit disk discovery
are used. USB requires host mount/swap information and a serial allowlist.
"""
from __future__ import annotations

import copy
import configparser
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import secrets
import shutil
import stat
import subprocess
import tempfile
import threading
import time
from datetime import datetime, timezone

ACTIVE = {"queued", "running", "waiting_media"}
FAT_LIMIT = 4 * 1024**3 - 1
MAX_ENTRIES = 100000


def now():
    return datetime.now(timezone.utc).isoformat()


def configured(name):
    return [v.strip() for v in os.environ.get(name, "").split(",") if v.strip()]


def run(args, *, timeout=60, input=None, check=True):
    try:
        result = subprocess.run(args, input=input, capture_output=True, text=True,
                                encoding="utf-8", errors="replace", timeout=timeout,
                                env={**os.environ, "LC_ALL": "C", "LANG": "C"})
    except FileNotFoundError as exc:
        raise ValueError(f"Werkzeug fehlt: {args[0]}") from exc
    except subprocess.TimeoutExpired as exc:
        raise ValueError(f"Zeitüberschreitung bei {args[0]}") from exc
    if check and result.returncode:
        detail = (result.stderr or result.stdout).strip()[-1500:]
        raise ValueError(f"{args[0]} fehlgeschlagen: {detail}")
    return result


def file_identity(path):
    s = path.stat()
    return [s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns]


def hash_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(4 * 1024**2), b""):
            digest.update(chunk)
    return digest.hexdigest()


def archive_tool():
    tool = shutil.which("7zz") or shutil.which("7z")
    if not tool:
        raise ValueError("7-Zip fehlt; ISO-Inhalte können nicht gelesen werden.")
    return tool


def safe_archive_path(value):
    # Windows FAT/exFAT path semantics are deliberately enforced for both modes.
    value = value.replace("\\", "/")
    p = PurePosixPath(value)
    if (not value or value.startswith("/") or any(ord(c) < 32 for c in value)
            or any(c in value for c in ':*?"<>|') or ".." in p.parts
            or any(part.endswith((".", " ")) for part in p.parts)
            or any(re.fullmatch(r"(?i)(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?", part)
                   for part in p.parts)):
        raise ValueError("Die ISO enthält einen nicht unterstützten oder unsicheren Dateipfad.")
    return str(p)


def parse_archive_listing(text):
    entries, seen = [], set()
    for record in re.split(r"\r?\n\s*\r?\n", text.strip()):
        fields = {}
        for line in record.splitlines():
            if " = " in line:
                key, value = line.split(" = ", 1)
                if key in fields:
                    raise ValueError("Mehrdeutige ISO-Dateiliste.")
                fields[key] = value
        if "Path" not in fields:
            continue
        if "Type" in fields:  # Archive-level header, if emitted by another 7-Zip build.
            continue
        path = safe_archive_path(fields["Path"])
        if path.casefold() in seen:
            raise ValueError("Die ISO enthält unter FAT/exFAT doppelte Dateinamen.")
        seen.add(path.casefold())
        attrs = fields.get("Attributes", "")
        if (fields.get("Symbolic Link") or fields.get("Hard Link")
                or re.search(r"(?:^|\s)l[rwx-]{9}", attrs)):
            raise ValueError("Verknüpfungen in ISO-Inhalten werden für USB nicht unterstützt.")
        directory = fields.get("Folder") == "+" or attrs.startswith("D")
        try:
            # 7-Zip's ISO handler leaves kpidSize unset for directories and
            # technical listing prints "Size = ". This is not a corrupt file.
            raw_size = fields.get("Size", "")
            size = 0 if directory and not raw_size else int(raw_size)
        except ValueError as exc:
            raise ValueError("Ungültige Dateigröße in der ISO.") from exc
        if size < 0:
            raise ValueError("Ungültige Dateigröße in der ISO.")
        entries.append({"path": path, "size": size, "directory": directory})
        if len(entries) > MAX_ENTRIES:
            raise ValueError("ISO enthält zu viele Dateien für diese Nightly.")
    if not entries:
        raise ValueError("Keine lesbaren ISO-Dateien gefunden.")
    file_names = {e["path"].casefold() for e in entries if not e["directory"]}
    for entry in entries:
        if any(str(p).casefold() in file_names for p in PurePosixPath(entry["path"]).parents
               if str(p) != "."):
            raise ValueError("Widersprüchliche Verzeichnisse in der ISO.")
    return entries


def parse_optical(text):
    media_match = re.search(r"Media current:\s*([^\r\n]+)", text)
    status_match = re.search(r"Media status\s*:\s*([^\r\n]+)", text)
    blocks = re.search(r"Media blocks\s*:\s*\d+\s+readable\s*,\s*(\d+)\s+writable", text)
    speeds = set(re.findall(r"Write speed(?:\s+[LHlh0])?\s*:\s*\d+k\s*,\s*([\d.]+)x(?:DVD|BD|D|B)\b", text))
    media = media_match.group(1).strip() if media_match else "Unbekannt"
    status = status_match.group(1).strip() if status_match else "Unbekannt"
    capacity = int(blocks.group(1)) * 2048 if blocks else 0
    blank = status.lower() == "is blank"
    # Overwritable media can be reported "blank" despite old data. Until there
    # is a separate explicit erase workflow, only write-once profiles are safe.
    supported = media.startswith(("DVD-R", "DVD+R", "BD-R")) and not any(
        marker in media for marker in ("RW", "RAM", "ROM", "BD-RE"))
    return {"media": media, "media_status": status, "size": capacity,
            "speeds": sorted({str(float(s)).removesuffix(".0") for s in speeds}, key=float),
            "speed_unit": "BD" if media.startswith("BD") else "DVD",
            "blank": blank, "available": blank and supported and capacity > 0,
            "reason": "" if blank and supported and capacity > 0 else
            ("Diese Nightly unterstützt nur DVD±R (auch DL) und BD-R. RW, RAM und RE werden nicht überschrieben."
             if not supported and media != "Unbekannt" else
             "Leeren DVD±R-/BD-R-Rohling einlegen. Vorhandene Daten werden nicht automatisch gelöscht.")}


def mount_devices(text):
    result = set()
    lines = text.splitlines()
    if not lines:
        raise ValueError("Host-Mountinformationen sind leer.")
    for line in lines:
        fields = line.split()
        if len(fields) < 10 or "-" not in fields or not re.fullmatch(r"\d+:\d+", fields[2]):
            raise ValueError("Host-Mountinformationen sind ungültig.")
        result.add(fields[2])
    return result


def flatten_devices(rows):
    for row in rows:
        yield row
        yield from flatten_devices(row.get("children", []))


def assigned_unraid_devices(text):
    parser = configparser.ConfigParser(interpolation=None, strict=True)
    try:
        parser.read_string(text)
    except configparser.Error as exc:
        raise ValueError("Unraid-Gerätezuordnung ist ungültig.") from exc
    if not parser.sections():
        raise ValueError("Unraid-Gerätezuordnung ist leer.")
    assigned = set()
    for section in parser.sections():
        value = parser.get(section, "device", fallback="").strip('" ')
        if value:
            if not re.fullmatch(r"(?:/dev/)?[a-zA-Z0-9._/-]+", value):
                raise ValueError("Unraid-Gerätezuordnung enthält einen ungültigen Gerätenamen.")
            assigned.add(Path(value).name)
    # A real Unraid state always includes its flash device. An empty generated
    # placeholder must not disable array/boot-drive protection.
    if not assigned:
        raise ValueError("Unraid-Gerätezuordnung enthält keine zugewiesenen Geräte.")
    return assigned


class Engine:
    def __init__(self, data_root: Path, iso_root: Path):
        self.data_root = Path(data_root).resolve()
        self.iso_root = Path(iso_root).resolve()
        self.history_dir = self.data_root / "jobs"
        self.history_dir.mkdir(parents=True, exist_ok=True)
        self.work_dir = self.data_root / "work"
        self.work_dir.mkdir(exist_ok=True)
        self.lock = threading.RLock()
        self.plan_lock = threading.Lock()
        self._plans = {}
        self._jobs = {}
        self._cache = {}
        self._active = None
        self._thread = None
        self._continue = threading.Event()
        self._closing = False
        for path in self.history_dir.glob("*.json"):
            try:
                job = json.loads(path.read_text(encoding="utf-8"))
                if not re.fullmatch(r"[a-f0-9]{24}", job["id"]):
                    continue
                if job["status"] in ACTIVE:
                    job.update(status="interrupted", phase="Unterbrochen", finished_at=now(),
                               error="Container wurde beendet. Der Auftrag wird nicht automatisch wiederholt.")
                self._jobs[job["id"]] = job
                self._save(job)
            except (OSError, ValueError, KeyError, TypeError):
                continue

    def _save(self, job):
        path = self.history_dir / f"{job['id']}.json"
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(job, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temp, path)

    def _update(self, job, **fields):
        with self.lock:
            job.update(fields)
            self._save(job)

    def _log(self, job, message):
        with self.lock:
            job["logs"].append(f"{now()}  {message}")
            job["logs"] = job["logs"][-1000:]
            self._save(job)

    def _source(self, source_id):
        if not isinstance(source_id, str) or not source_id or "\\" in source_id:
            raise ValueError("Ungültige ISO-Auswahl.")
        rel = PurePosixPath(source_id)
        if rel.is_absolute() or ".." in rel.parts or ":" in source_id:
            raise ValueError("ISO muss innerhalb des freigegebenen ISO-Ordners liegen.")
        candidate = self.iso_root.joinpath(*rel.parts)
        # Reject any symlink/reparse traversal, including symlinks inside the source root.
        current = self.iso_root
        for part in rel.parts:
            current = current / part
            if current.is_symlink():
                raise ValueError("ISO-Verknüpfungen werden nicht zugelassen.")
        resolved = candidate.resolve()
        if not resolved.is_relative_to(self.iso_root) or not resolved.is_file() or resolved.suffix.lower() != ".iso":
            raise ValueError("ISO wurde nicht gefunden.")
        if resolved.stat().st_size == 0:
            raise ValueError("Die ISO ist leer.")
        return resolved

    def sources(self):
        rows = []
        if not self.iso_root.is_dir():
            return rows
        for base, directories, files in os.walk(self.iso_root, followlinks=False):
            directories[:] = sorted(d for d in directories if not (Path(base) / d).is_symlink())
            for name in sorted(files):
                path = Path(base) / name
                if path.suffix.lower() != ".iso" or path.is_symlink():
                    continue
                try:
                    s = path.stat()
                    if not stat.S_ISREG(s.st_mode):
                        continue
                    rows.append({"id": path.relative_to(self.iso_root).as_posix(), "name": name,
                                 "size": s.st_size, "mtime": datetime.fromtimestamp(s.st_mtime, timezone.utc).isoformat()})
                except OSError:
                    continue
                if len(rows) >= 5000:
                    return rows
        return rows

    def inspect_source(self, source_id):
        path = self._source(source_id)
        identity = file_identity(path)
        with self.lock:
            cached = self._cache.get(source_id)
            if cached and cached["identity"] == identity:
                return copy.deepcopy(cached["public"])
        checksum = hash_file(path)
        boot, entries, warnings = [], [], []
        try:
            listing = run([archive_tool(), "l", "-slt", "-ba", "--", str(path)], timeout=180).stdout
            entries = parse_archive_listing(listing)
        except ValueError as exc:
            warnings.append(str(exc))
        names = {e["path"].casefold() for e in entries if not e["directory"]}
        uefi = any(re.fullmatch(r"efi/boot/boot(x64|ia32|aa64|arm)\.efi", name) for name in names)
        windows = uefi and "sources/boot.wim" in names and any(n in names for n in ("sources/install.wim", "sources/install.esd"))
        if uefi:
            boot.append("UEFI-Dateien vorhanden")
        try:
            info = run(["xorriso", "-indev", str(path), "-report_el_torito", "plain"], check=False)
            text = info.stdout + info.stderr
            if re.search(r"El Torito boot img\s*:\s*\d+\s+BIOS", text):
                boot.append("BIOS (DVD/Blu-ray)")
            if re.search(r"El Torito boot img\s*:\s*\d+\s+UEFI", text) and not uefi:
                boot.append("UEFI (DVD/Blu-ray)")
        except ValueError:
            pass
        if file_identity(path) != identity:
            raise ValueError("Die ISO wurde während der Prüfung verändert. Bitte erneut prüfen.")
        modes = (["windows-uefi"] if windows else []) + (["data"] if entries else [])
        public = {"id": source_id, "name": path.name, "size": identity[2], "sha256": checksum,
                  "boot": boot, "usb_modes": modes, "warnings": warnings,
                  "extracted_size": sum(e["size"] for e in entries if not e["directory"]),
                  "file_count": sum(not e["directory"] for e in entries)}
        with self.lock:
            self._cache[source_id] = {"identity": identity, "public": public, "entries": entries}
        return copy.deepcopy(public)

    def _lsblk(self):
        result = run(["lsblk", "--json", "--bytes", "--paths", "--output",
                      "NAME,TYPE,SIZE,MODEL,SERIAL,TRAN,RM,RO,MAJ:MIN,MOUNTPOINTS,FSTYPE,LABEL,PKNAME"])
        try:
            return json.loads(result.stdout)["blockdevices"]
        except (ValueError, KeyError) as exc:
            raise ValueError("Geräteinformationen konnten nicht gelesen werden.") from exc

    def _device_identity(self, path, row=None):
        s = Path(path).stat()
        if not stat.S_ISBLK(s.st_mode):
            raise ValueError("Ziel ist kein Blockgerät.")
        node = Path("/sys/class/block") / Path(path).name
        serial = str((row or {}).get("serial") or "").strip()
        return {"rdev": s.st_rdev, "sysfs": str(node.resolve()), "serial": serial,
                "size": int((row or {}).get("size") or 0), "model": str((row or {}).get("model") or "").strip()}

    def _usb(self, path, rows):
        row = next((r for r in flatten_devices(rows) if r["name"] == path), None)
        if not row or row.get("type") != "disk":
            raise ValueError("Freigegebener USB-Datenträger wurde nicht gefunden.")
        serial = str(row.get("serial") or "").strip()
        if row.get("tran") != "usb" or not serial or serial not in configured("USB_SERIALS"):
            raise ValueError("Nur USB-Geräte mit ausdrücklich freigegebener Seriennummer sind erlaubt.")
        if row.get("ro"):
            raise ValueError("USB-Gerät ist schreibgeschützt.")
        descendants = list(flatten_devices([row]))
        ids = {str(r["maj:min"]) for r in descendants}
        mounts = Path(os.environ.get("HOST_MOUNTINFO", "/host/mountinfo"))
        swaps = Path(os.environ.get("HOST_SWAPS", "/host/swaps"))
        try:
            mounted = mount_devices(mounts.read_text(encoding="utf-8"))
            swap_lines = swaps.read_text(encoding="utf-8").splitlines()
            if not swap_lines or not swap_lines[0].startswith("Filename"):
                raise ValueError("Host-Swapinformationen sind ungültig.")
        except OSError as exc:
            raise ValueError("USB benötigt lesbare Host-Mount- und Swapinformationen (siehe Einrichtung).") from exc
        if ids & mounted or any(any(v for v in r.get("mountpoints", []) or []) for r in descendants):
            raise ValueError("USB oder eine seiner Partitionen ist auf dem Host eingehängt. Dort zuerst sicher aushängen.")
        try:
            assignments = Path(os.environ.get("HOST_DISKS_INI", "/host/emhttp/disks.ini")).read_text(encoding="utf-8")
            assigned = assigned_unraid_devices(assignments)
        except OSError as exc:
            raise ValueError("USB benötigt Unraids aktuelle Gerätezuordnung: /var/local/emhttp read-only durchreichen.") from exc
        if any(Path(item["name"]).name in assigned for item in descendants):
            raise ValueError("USB ist Unraid als Boot-, Array- oder Pool-Datenträger zugewiesen und gesperrt.")
        # Include swap file backing mounts through the mount check and device names for swap partitions.
        names = {r["name"] for r in descendants}
        if any(line.split()[0] in names for line in swap_lines[1:] if line.split()):
            raise ValueError("USB wird als Swap verwendet.")
        for item in descendants:
            name = Path(item["name"]).name
            holders = Path("/sys/class/block") / name / "holders"
            if not holders.is_dir():
                raise ValueError("USB-Topologie ist nicht vollständig lesbar.")
            if any(holders.iterdir()):
                raise ValueError("USB wird durch RAID, Verschlüsselung oder einen anderen Datenträger verwendet.")
            label = str(item.get("label") or "").casefold()
            fs = str(item.get("fstype") or "").casefold()
            if label == "unraid" or fs in {"linux_raid_member", "zfs_member", "btrfs"}:
                raise ValueError("System-, Array- und Pool-Datenträger sind als USB-Ziel gesperrt.")
        partition = path + "1"
        part = next((r for r in descendants if r["name"] == partition and r.get("type") == "part"), None)
        if not part or not Path(partition).exists():
            raise ValueError("Für USB muss eine bestehende erste Partition zusätzlich als Gerät durchgereicht sein.")
        disk_stat, part_stat = Path(path).stat(), Path(partition).stat()
        # A renamed/mis-mapped Docker --device node must never borrow a different
        # host disk's lsblk serial/assignment metadata.
        if not stat.S_ISBLK(disk_stat.st_mode) or f"{os.major(disk_stat.st_rdev)}:{os.minor(disk_stat.st_rdev)}" != str(row["maj:min"]):
            raise ValueError("USB-Geräteknoten und Host-Geräteidentität stimmen nicht überein. Pfade unverändert durchreichen.")
        if f"{os.major(part_stat.st_rdev)}:{os.minor(part_stat.st_rdev)}" != str(part["maj:min"]):
            raise ValueError("USB-Partitionsknoten und Host-Geräteidentität stimmen nicht überein.")
        if not stat.S_ISBLK(part_stat.st_mode) or os.major(part_stat.st_rdev) != os.major(disk_stat.st_rdev) or os.minor(part_stat.st_rdev) != os.minor(disk_stat.st_rdev) + 1:
            raise ValueError("USB-Partition gehört nicht zum ausgewählten Datenträger.")
        for device in (path, partition):
            descriptor = os.open(device, os.O_WRONLY | os.O_NONBLOCK)
            os.close(descriptor)  # Permission check only; no bytes written.
        size = int(row.get("size") or 0)
        if size < 512 * 1024**2:
            raise ValueError("USB-Ziel muss mindestens 512 MiB groß sein.")
        return {"id": path, "kind": "usb", "name": str(row.get("model") or Path(path).name).strip(),
                "size": size, "serial": serial, "available": True, "reason": "", "media": "USB",
                "speeds": [], "identity": self._device_identity(path, row), "partition": partition}

    def _optical(self, path, row=None):
        identity = self._device_identity(path, row)
        identity["size"] = 0  # Medium capacity is not hardware identity.
        info = run(["xorriso", "-outdev", path, "-toc", "-list_speeds"], timeout=30, check=False)
        parsed = parse_optical(info.stdout + info.stderr)
        return {"id": path, "kind": "optical", "name": identity["model"] or Path(path).name,
                "serial": identity["serial"], "identity": identity, **parsed}

    def devices(self):
        result = []
        try:
            rows = self._lsblk()
        except ValueError:
            rows = []
        with self.lock:
            active = self._jobs.get(self._active)
            if active and active["status"] in {"queued", "running"}:
                # Never run media probes against a drive currently writing/verifying.
                busy = copy.deepcopy(active["device"])
                busy.update(available=False, reason="Gerät ist durch den aktiven Auftrag belegt.")
            else:
                busy = None
        for kind, paths, pattern in [("optical", configured("OPTICAL_DEVICES"), r"/dev/sr\d+"),
                                     ("usb", configured("USB_DEVICES"), r"/dev/sd[a-z]+")]:
            for path in paths:
                if busy and busy["id"] == path:
                    result.append(busy)
                    continue
                try:
                    if not re.fullmatch(pattern, path):
                        raise ValueError("Ungültiger Gerätepfad in der Container-Konfiguration.")
                    if kind == "usb":
                        device = self._usb(path, rows)
                    else:
                        row = next((r for r in flatten_devices(rows) if r["name"] == path), None)
                        device = self._optical(path, row)
                    result.append({k: v for k, v in device.items() if k != "identity"})
                except (ValueError, OSError) as exc:
                    result.append({"id": path, "kind": kind, "name": Path(path).name, "size": 0,
                                   "serial": "", "available": False, "reason": str(exc), "media": "", "speeds": []})
        return result

    def _target(self, path, mode):
        kind = "optical" if mode == "optical" else "usb"
        allowlist = configured("OPTICAL_DEVICES" if kind == "optical" else "USB_DEVICES")
        pattern = r"/dev/sr\d+" if kind == "optical" else r"/dev/sd[a-z]+"
        if path not in allowlist or not re.fullmatch(pattern, path):
            raise ValueError("Zielgerät ist nicht freigegeben.")
        rows = self._lsblk()
        if kind == "usb":
            device = self._usb(path, rows)
        else:
            row = next((r for r in flatten_devices(rows) if r["name"] == path), None)
            device = self._optical(path, row)
        if not device["available"]:
            raise ValueError(device["reason"])
        return device

    def _usb_permissions(self):
        # A harmless private tmpfs proves that mount capabilities/security policy work
        # BEFORE partitioning any user device. It is always removed again.
        with tempfile.TemporaryDirectory(prefix="mount-check-", dir=self.work_dir) as folder:
            run(["mount", "-t", "tmpfs", "-o", "size=1m,nodev,nosuid,noexec", "tmpfs", folder])
            run(["umount", folder])

    def plan(self, request):
        with self.plan_lock:
            with self.lock:
                if self._active:
                    raise ValueError("Es läuft bereits ein Auftrag.")
            mode = request.get("mode")
            if not isinstance(mode, str) or mode not in {"optical", "windows-uefi", "data"}:
                raise ValueError("Unbekannter Schreibmodus.")
            source = self.inspect_source(request.get("source"))
            expected = str(request.get("expected_sha256") or "").strip().lower()
            if expected and (not re.fullmatch(r"[a-f0-9]{64}", expected) or expected != source["sha256"]):
                raise ValueError("Die SHA-256-Prüfsumme stimmt nicht mit dem erwarteten Wert überein.")
            device = self._target(request.get("device"), mode)
            copies = request.get("copies", 1)
            if type(copies) is not int or not 1 <= copies <= 20 or (mode != "optical" and copies != 1):
                raise ValueError("Ungültige Anzahl: DVD/Blu-ray 1–20, USB genau 1.")
            speed = str(request.get("speed", "auto"))
            if mode == "optical" and speed != "auto" and speed not in device["speeds"]:
                raise ValueError("Die gewählte Geschwindigkeit wurde vom Laufwerk nicht angeboten.")
            if mode != "optical" and mode not in source["usb_modes"]:
                raise ValueError("Diese ISO unterstützt den ausgewählten USB-Modus nicht.")
            if mode == "optical" and source["size"] > device["size"]:
                raise ValueError("Die ISO passt nicht auf den eingelegten Rohling.")
            if mode == "optical" and source["size"] % 2048:
                raise ValueError("ISO-Größe ist nicht durch 2048 teilbar; Datei zuerst prüfen.")
            if mode != "optical":
                if source["extracted_size"] + 128 * 1024**2 > device["size"]:
                    raise ValueError("Die ISO-Inhalte passen nicht auf den USB-Stick.")
                entries = self._cache[source["id"]]["entries"]
                if mode == "windows-uefi" and any(e["size"] > FAT_LIMIT and e["path"].casefold() != "sources/install.wim" for e in entries):
                    raise ValueError("Die Windows-ISO enthält eine zu große FAT32-Datei außerhalb von install.wim.")
                self._usb_permissions()
            for option in ("verify", "eject"):
                if option in request and type(request[option]) is not bool:
                    raise ValueError("Ungültige Schreiboption.")
            token = secrets.token_urlsafe(32)
            confirmation = "START" if mode == "optical" else f"LÖSCHEN {device['serial']}"
            result = {"token": token, "expires_at": datetime.fromtimestamp(time.time() + 300, timezone.utc).isoformat(),
                      "source": source, "device": {k: v for k, v in device.items() if k != "identity"},
                      "mode": mode, "speed": speed, "copies": copies,
                      "verify": request.get("verify", True), "eject": request.get("eject", False),
                      "summary": "ISO unverändert auf DVD/Blu-ray brennen" if mode == "optical" else
                      ("USB vollständig löschen; Windows-Installationsstick für UEFI (FAT32) erstellen" if mode == "windows-uefi" else
                       "USB vollständig löschen; ISO-Dateien auf exFAT kopieren (kein Bootversprechen)"),
                      "confirmation": confirmation}
            with self.lock:
                self._plans = {k: v for k, v in self._plans.items() if v["expires"] > time.time()}
                self._plans[token] = {"public": copy.deepcopy(result), "expires": time.time() + 300,
                                      "identity": device["identity"], "source_identity": self._cache[source["id"]]["identity"]}
            return result

    def start(self, token, confirmation):
        with self.lock:
            if self._closing or self._active:
                raise ValueError("Es läuft bereits ein Auftrag oder der Dienst wird beendet.")
            if not isinstance(token, str):
                raise ValueError("Ungültige Auftragsfreigabe.")
            plan = self._plans.get(token)
            if not plan or plan["expires"] < time.time():
                raise ValueError("Freigabe ist abgelaufen. Auftrag bitte erneut prüfen.")
            if not isinstance(confirmation, str) or not secrets.compare_digest(confirmation.encode(), plan["public"]["confirmation"].encode()):
                raise ValueError("Bestätigung stimmt nicht überein.")
            self._plans.pop(token)
            details = copy.deepcopy(plan["public"])
            details.pop("token", None)
            details.pop("confirmation", None)
            job = {**details, "id": secrets.token_hex(12), "status": "queued", "phase": "Vorbereitung",
                   "progress": None, "copy": 1, "started_at": now(), "finished_at": None,
                   "logs": [], "error": None, "results": []}
            self._jobs[job["id"]] = job
            self._active = job["id"]
            self._save(job)
            self._continue.clear()
            self._thread = threading.Thread(target=self._worker, args=(job, plan), name="burner-job", daemon=False)
            self._thread.start()
            return copy.deepcopy(job)

    def _validate_plan(self, plan):
        if self._closing:
            raise ValueError("Dienst wird beendet; kein neuer Schreibvorgang wird gestartet.")
        public = plan["public"]
        path = self._source(public["source"]["id"])
        if file_identity(path) != plan["source_identity"]:
            raise ValueError("ISO wurde seit der Bestätigung verändert.")
        target = self._target(public["device"]["id"], public["mode"])
        if target["identity"] != plan["identity"]:
            raise ValueError("Das Zielgerät wurde seit der Bestätigung verändert oder ausgetauscht.")
        size = public["source"]["size"] if public["mode"] == "optical" else public["source"]["extracted_size"] + 128 * 1024**2
        if target["size"] < size:
            raise ValueError("Zielmedium ist zu klein.")
        if public["mode"] == "optical" and public["speed"] != "auto" and public["speed"] not in target["speeds"]:
            raise ValueError("Der neue Rohling bietet die bestätigte Brenngeschwindigkeit nicht an.")
        return path, target

    def _snapshot(self, job, plan, folder):
        path, _ = self._validate_plan(plan)
        needed = job["source"]["size"] + 64 * 1024**2
        if job["mode"] != "optical":
            needed += job["source"]["extracted_size"] * 2
        if shutil.disk_usage(folder).free < needed:
            raise ValueError("Im Appdata-Ordner ist zu wenig Platz für die sichere ISO-Arbeitskopie.")
        target = folder / "source.iso"
        self._update(job, phase="ISO-Arbeitskopie und Prüfsumme", progress=0)
        digest, copied = hashlib.sha256(), 0
        with path.open("rb") as src, target.open("xb") as dst:
            for chunk in iter(lambda: src.read(4 * 1024**2), b""):
                dst.write(chunk)
                digest.update(chunk)
                copied += len(chunk)
                if copied > job["source"]["size"]:
                    raise ValueError("ISO wurde während der Vorbereitung verändert.")
            dst.flush()
            os.fsync(dst.fileno())
        if copied != job["source"]["size"] or digest.hexdigest() != job["source"]["sha256"]:
            raise ValueError("ISO-Arbeitskopie stimmt nicht mit der freigegebenen Prüfsumme überein.")
        self._log(job, f"ISO SHA-256: {digest.hexdigest()}")
        return target

    def _logged_command(self, job, args, input=None):
        self._log(job, "Werkzeug: " + Path(args[0]).name)
        proc = subprocess.Popen(args, stdin=subprocess.PIPE if input else subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                encoding="utf-8", errors="replace", bufsize=1,
                                env={**os.environ, "LC_ALL": "C", "LANG": "C"})
        delayed_error = None
        try:
            if input:
                try:
                    proc.stdin.write(input)
                    proc.stdin.close()
                except BrokenPipeError:
                    pass  # Drain the tool's diagnostic before reporting its exit code.
            for line in proc.stdout:
                line = line.strip()
                if line and delayed_error is None:
                    try:
                        self._log(job, line[:1500])
                        written = re.search(r"Track\s+\d+:\s*(\d+)\s+of\s+(\d+)\s+MB\s+written", line)
                        if written and int(written.group(2)) > 0:
                            self._update(job, progress=min(100, round(100 * int(written.group(1)) / int(written.group(2)), 1)))
                    except OSError as exc:
                        # A full appdata disk must not orphan a still-writing process.
                        # Keep draining output and wait for its normal exit first.
                        delayed_error = exc
        finally:
            if input and not proc.stdin.closed:
                try:
                    proc.stdin.close()
                except OSError:
                    pass
            # Also retain the device lock on an unexpected parser/logging error.
            # No child may outlive this routine while another job starts writing.
            try:
                for _ in proc.stdout:
                    pass
            finally:
                code = proc.wait()
                proc.stdout.close()
        if delayed_error:
            raise delayed_error
        if code:
            raise ValueError(f"{Path(args[0]).name} ist fehlgeschlagen; siehe Protokoll.")

    def _burn(self, job, plan, iso):
        _, target = self._validate_plan(plan)
        speed = "0" if job["speed"] == "auto" else job["speed"] + ("b" if target["speed_unit"] == "BD" else "d")
        self._update(job, phase="Brennen", progress=None)
        self._log(job, f"Kopie {job['copy']}/{job['copies']}: {target['media']}; Geschwindigkeit {job['speed']}.")
        self._logged_command(job, ["xorriso", "-as", "cdrecord", "-v", "dev=" + target["id"],
                                   "speed=" + speed, "-nopad", "-data", str(iso)])
        if job["verify"]:
            self._verify_optical(job, target["id"])
        if job["eject"] or job["copy"] < job["copies"]:
            run(["eject", target["id"]])

    def _verify_optical(self, job, device):
        self._update(job, phase="Rohling vollständig zurücklesen", progress=0)
        # Direct I/O bypasses the kernel page cache; compare exactly ISO length,
        # not padding/unused trailing sectors of the disc.
        with tempfile.TemporaryFile() as errors:
            proc = subprocess.Popen(["dd", f"if={device}", "bs=1M", "iflag=direct,count_bytes",
                                     f"count={job['source']['size']}", "status=none"],
                                    stdout=subprocess.PIPE, stderr=errors)
            digest, read = hashlib.sha256(), 0
            try:
                for chunk in iter(lambda: proc.stdout.read(4 * 1024**2), b""):
                    digest.update(chunk)
                    read += len(chunk)
                    self._update(job, progress=round(100 * read / job["source"]["size"], 1))
                code = proc.wait()
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
            if code or read != job["source"]["size"] or digest.hexdigest() != job["source"]["sha256"]:
                errors.seek(0)
                detail = errors.read(1500).decode("utf-8", "replace")
                raise ValueError("Rohlingprüfung fehlgeschlagen: ISO-Prüfsumme/Leselänge abweichend. " + detail)
        self._log(job, "Rohling bytegenau gegen die ISO geprüft: SHA-256 stimmt überein.")

    def _extract(self, job, iso, tree):
        listing = run([archive_tool(), "l", "-slt", "-ba", "--", str(iso)], timeout=180).stdout
        entries = parse_archive_listing(listing)
        total = sum(e["size"] for e in entries if not e["directory"])
        copied = 0
        tree.mkdir()
        self._update(job, phase="ISO-Dateien vorbereiten", progress=0)
        # -so extracts each validated entry as bytes; the archiver never chooses
        # a filesystem destination and cannot create links or traverse paths.
        for entry in entries:
            target = tree.joinpath(*PurePosixPath(entry["path"]).parts)
            if entry["directory"]:
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as out, tempfile.TemporaryFile() as errors:
                proc = subprocess.Popen([archive_tool(), "x", "-so", "-spd", "-bsp0", "-bse2", "--", str(iso), entry["path"]],
                                        stdout=subprocess.PIPE, stderr=errors)
                actual = 0
                try:
                    for chunk in iter(lambda: proc.stdout.read(1024**2), b""):
                        actual += len(chunk)
                        if actual > entry["size"]:
                            raise ValueError("ISO-Datei wurde mit unerwarteter Größe extrahiert.")
                        out.write(chunk)
                    if proc.wait() or actual != entry["size"]:
                        raise ValueError("ISO-Datei konnte nicht vollständig extrahiert werden: " + entry["path"])
                finally:
                    if proc.poll() is None:
                        proc.kill()
                        proc.wait()
            copied += actual
            self._update(job, progress=round(100 * copied / max(total, 1), 1))
        if job["mode"] == "windows-uefi":
            install = next((tree.joinpath(*PurePosixPath(e["path"]).parts) for e in entries
                            if e["path"].casefold() == "sources/install.wim"), None)
            if install and install.stat().st_size > FAT_LIMIT:
                self._update(job, phase="Windows-Abbild für FAT32 aufteilen", progress=None)
                self._logged_command(job, ["wimlib-imagex", "split", str(install), str(install.with_suffix(".swm")), "3800"])
                install.unlink()
        manifest = {}
        for base, dirs, files in os.walk(tree, followlinks=False):
            for name in dirs + files:
                if (Path(base) / name).is_symlink():
                    raise ValueError("Unerwartete Verknüpfung in der Arbeitskopie.")
            for name in files:
                path = Path(base) / name
                if job["mode"] == "windows-uefi" and path.stat().st_size > FAT_LIMIT:
                    raise ValueError("Eine Datei überschreitet die FAT32-Grenze.")
                manifest[path.relative_to(tree).as_posix()] = {"size": path.stat().st_size, "sha256": hash_file(path)}
        return manifest

    def _write_usb(self, job, plan, iso, folder):
        tree = folder / "files"
        manifest = self._extract(job, iso, tree)
        self._usb_permissions()
        _, device = self._validate_plan(plan)  # Immediately before destructive operation.
        self._log(job, f"USB freigegeben: {device['id']}, {device['name']}, Seriennummer {device['serial']}, {device['size']} Byte.")
        partition = device["partition"]
        mountpoint = folder / "target"
        mount_marker = folder / "target-mounted"
        mountpoint.mkdir()
        # Existing partition node was permission-checked before any write. GPT
        # retains first partition number and major/minor; no wildcard device access.
        self._update(job, phase="USB partitionieren und formatieren", progress=None)
        partition_type = "C12A7328-F81F-11D2-BA4B-00A0C93EC93B" if job["mode"] == "windows-uefi" else "EBD0A0A2-B9E5-4433-87C0-68B6B72699C7"
        self._logged_command(job, ["sfdisk", "--lock=yes", "--wipe", "always", device["id"]],
                             input=f"label: gpt\nstart=1MiB, type={partition_type}\n")
        run(["blockdev", "--rereadpt", device["id"]])
        run(["udevadm", "settle", "--timeout=10"], check=False)
        # Never blindly format a stale node after re-partitioning.
        row = next((r for r in flatten_devices(self._lsblk()) if r["name"] == device["id"]), None)
        if self._device_identity(device["id"], row) != plan["identity"]:
            raise ValueError("USB-Identität hat sich während der Partitionierung geändert.")
        part = next((r for r in flatten_devices([row] if row else []) if r["name"] == partition), None)
        if not part or part.get("type") != "part" or int(part.get("size") or 0) < sum(v["size"] for v in manifest.values()) + 64 * 1024**2:
            raise ValueError("Neue USB-Partition wurde nicht sicher erkannt oder ist zu klein.")
        # Host automounters must not claim the new partition between partitioning and format.
        self._usb(device["id"], self._lsblk())
        if job["mode"] == "windows-uefi":
            self._logged_command(job, ["mkfs.vfat", "-F", "32", "-n", "XELAVIE", partition])
            filesystem = "vfat"
        else:
            self._logged_command(job, ["mkfs.exfat", "-L", "XELAVIE", partition])
            filesystem = "exfat"
        mounted = False
        try:
            mount_marker.touch()
            run(["mount", "-t", filesystem, "-o", "rw,nodev,nosuid,noexec", partition, str(mountpoint)])
            mounted = True
            self._update(job, phase="Dateien auf USB schreiben", progress=0)
            for base, directories, _ in os.walk(tree):
                for directory in directories:
                    relative = (Path(base) / directory).relative_to(tree)
                    (mountpoint / relative).mkdir(parents=True, exist_ok=True)
            total = sum(v["size"] for v in manifest.values())
            copied = 0
            for rel, info in manifest.items():
                src, dst = tree / rel, mountpoint / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                with src.open("rb") as incoming, dst.open("xb") as outgoing:
                    for chunk in iter(lambda: incoming.read(4 * 1024**2), b""):
                        outgoing.write(chunk)
                        copied += len(chunk)
                        self._update(job, progress=round(100 * copied / max(total, 1), 1))
                    outgoing.flush()
                    os.fsync(outgoing.fileno())
            os.sync()
            run(["umount", str(mountpoint)])
            mounted = False
            mount_marker.unlink()
            if job["verify"]:
                self._update(job, phase="USB-Dateien zurücklesen und prüfen", progress=0)
                run(["blockdev", "--flushbufs", partition])
                mount_marker.touch()
                run(["mount", "-t", filesystem, "-o", "ro,nodev,nosuid,noexec", partition, str(mountpoint)])
                mounted = True
                for index, (rel, info) in enumerate(manifest.items(), 1):
                    target = mountpoint / rel
                    if target.stat().st_size != info["size"] or hash_file(target) != info["sha256"]:
                        raise ValueError("USB-Dateiprüfung fehlgeschlagen: " + rel)
                    self._update(job, progress=round(index / len(manifest) * 100, 1))
                self._log(job, f"{len(manifest)} USB-Dateien einschließlich erzeugter SWM-Dateien per SHA-256 geprüft.")
            self._log(job, "USB-Dateien wurden synchronisiert; der Datenträger wird ausgehängt.")
        finally:
            if mounted:
                run(["umount", str(mountpoint)])
                mount_marker.unlink()
        if job["eject"]:
            run(["eject", device["id"]])

    def _worker(self, job, plan):
        folder = None
        try:
            self._update(job, status="running")
            folder = Path(tempfile.mkdtemp(prefix=f"job-{job['id']}-", dir=self.work_dir))
            try:
                iso = self._snapshot(job, plan, folder)
                if job["mode"] == "optical":
                    for number in range(1, job["copies"] + 1):
                        self._update(job, copy=number)
                        started = now()
                        self._burn(job, plan, iso)
                        job["results"].append({"copy": number, "started_at": started, "finished_at": now(), "verified": job["verify"], "result": "completed"})
                        self._save(job)
                        if number < job["copies"]:
                            self._continue.clear()
                            self._update(job, status="waiting_media", phase="Neuen leeren Rohling einlegen und fortsetzen", progress=None)
                            self._log(job, f"Kopie {number} fertig. Warte auf einen neuen leeren Rohling.")
                            while not self._closing and not self._continue.wait(timeout=1):
                                pass
                            if self._closing:
                                raise ValueError("Auftrag beim Warten auf den nächsten Rohling beendet.")
                            self._update(job, status="running")
                else:
                    self._write_usb(job, plan, iso, folder)
                    job["results"].append({"copy": 1, "finished_at": now(), "verified": job["verify"], "result": "completed"})
            finally:
                # NEVER recursively remove a workspace containing a mounted
                # target. A failed unmount retains the staging directory for
                # explicit operator recovery; deleting it would delete USB data.
                target = folder / "target"
                if (folder / "target-mounted").exists() or (target.exists() and os.path.ismount(target)):
                    self._log(job, f"Arbeitsordner bleibt erhalten: {folder}. USB-Ziel ist noch eingehängt.")
                else:
                    shutil.rmtree(folder)
            self._log(job, "Auftrag erfolgreich abgeschlossen.")
            self._update(job, status="completed", phase="Abgeschlossen", progress=100, finished_at=now())
        except Exception as exc:
            try:
                self._log(job, "Fehler: " + str(exc))
            except OSError:
                job["logs"].append("Protokoll konnte nicht gespeichert werden (Appdata prüfen).")
            job.update(status="failed", phase="Fehlgeschlagen", error=str(exc), finished_at=now())
            try:
                self._save(job)
            except OSError:
                pass  # Failure remains visible in memory even if storage is full.
        finally:
            with self.lock:
                self._active = None

    def jobs(self):
        with self.lock:
            return copy.deepcopy(sorted(self._jobs.values(), key=lambda job: job["started_at"], reverse=True)[:100])

    def job(self, job_id):
        with self.lock:
            if job_id not in self._jobs:
                raise ValueError("Auftrag wurde nicht gefunden.")
            return copy.deepcopy(self._jobs[job_id])

    def continue_job(self, job_id):
        with self.lock:
            job = self._jobs.get(job_id)
            if not job or job["status"] != "waiting_media" or self._active != job_id:
                raise ValueError("Dieser Auftrag wartet nicht auf einen Rohling.")
            device = self._target(job["device"]["id"], "optical")
            if device["size"] < job["source"]["size"]:
                raise ValueError("Der neue Rohling ist zu klein.")
            self._update(job, status="running", phase="Nächste Kopie vorbereiten", progress=None)
            self._continue.set()
            return copy.deepcopy(job)

    def shutdown(self):
        self._closing = True
        self._continue.set()
        if self._thread and self._thread.is_alive():
            # Finish an already running device command rather than orphaning it.
            # Container SIGKILL cannot be handled; recovery marks that job interrupted.
            self._thread.join()
