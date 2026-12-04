"""Exercise the shipped application and Linux tools without any real device access."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request


def main():
    required = ("xorriso", "dvd+rw-mediainfo", "lsblk", "sfdisk", "mkfs.vfat",
                "mkfs.exfat", "wimlib-imagex", "mount", "umount", "eject", "blockdev", "dd", "udevadm")
    for tool in required:
        assert shutil.which(tool), f"Missing runtime tool: {tool}"
    assert shutil.which("7zz") or shutil.which("7z"), "Missing 7-Zip"
    root = Path(__file__).resolve().parents[1]
    version = (root / "VERSION").read_text().strip()
    with tempfile.TemporaryDirectory(prefix="burner-smoke-") as temporary:
        temporary = Path(temporary)
        source = temporary / "source"
        source.mkdir()
        (source / "readme.txt").write_text("Xelavie Burner HTTP integration fixture\n")
        (source / "Folder").mkdir()
        (source / "Folder" / "setup test.txt").write_bytes(b"Nested filename and spaces\x00\x01\x02")
        isos = temporary / "isos"
        isos.mkdir()
        fixture = isos / "Smoke fixture.iso"
        subprocess.run(["xorriso", "-as", "mkisofs", "-R", "-J", "-o", str(fixture), str(source)],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        expected_hash = hashlib.sha256(fixture.read_bytes()).hexdigest()
        # Exercise the actual streaming extraction command, not a command mock.
        # All paths are regular files in this private temporary directory.
        sys.path.insert(0, str(root))
        from app.backend import Engine
        extraction_engine = Engine(temporary / "extract-data", isos)
        extracted = temporary / "extracted"
        try:
            manifest = extraction_engine._extract(
                {"id": "1" * 24, "logs": [], "mode": "data"}, fixture, extracted)
            expected_files = {p.relative_to(source).as_posix().casefold(): p.read_bytes()
                              for p in source.rglob("*") if p.is_file()}
            actual_files = {relative.casefold(): (extracted / relative).read_bytes() for relative in manifest}
            assert actual_files == expected_files, "Real ISO extraction altered the fixture files"
        finally:
            extraction_engine.shutdown()
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        environment = os.environ | {
            "PORT": str(port), "BIND_HOST": "127.0.0.1", "DATA_ROOT": str(temporary / "data"),
            "ISO_ROOT": str(isos), "OPTICAL_DEVICES": "", "USB_DEVICES": "",
            "USB_SERIALS": "", "AUTH_USER": "", "AUTH_PASSWORD": "",
        }
        base = f"http://127.0.0.1:{port}"

        def request(path, payload=None, csrf=None):
            headers = {}
            if csrf:
                headers["X-CSRF-Token"] = csrf
            data = None
            if payload is not None:
                data = json.dumps(payload).encode()
                headers["Content-Type"] = "application/json"
                headers["Origin"] = base
            with urllib.request.urlopen(urllib.request.Request(base + path, data=data, headers=headers),
                                        timeout=30) as response:
                content = response.read()
                return json.loads(content) if response.headers.get_content_type() == "application/json" else content

        with (temporary / "server.log").open("w+") as log:
            process = subprocess.Popen([sys.executable, "-m", "app.server"], cwd=root,
                                       env=environment, stdout=log, stderr=subprocess.STDOUT)
            try:
                for attempt in range(100):
                    if process.poll() is not None:
                        raise RuntimeError("Server exited before becoming ready")
                    try:
                        request("/healthz")
                        break
                    except (OSError, urllib.error.URLError):
                        time.sleep(0.1)
                else:
                    raise RuntimeError("Server did not become ready")
                state = request("/api/state")
                assert state["version"] == version, state
                assert state["devices"] == [], "Smoke must not discover any host device"
                assert state["jobs"] == [], "A fresh store must have no fake jobs"
                assert state["csrf"]
                assert len(state["sources"]) == 1, state["sources"]
                source_id = state["sources"][0]["id"]
                inspected = request("/api/source?id=" + urllib.parse.quote(source_id))
                assert inspected["sha256"] == expected_hash, inspected
                assert "data" in inspected["usb_modes"], inspected
                assert "windows-uefi" not in inspected["usb_modes"], inspected
                assert b"<html" in request("/").lower()
                try:
                    request("/api/plan", {"source": source_id, "device": "/dev/sdz", "mode": "data"}, state["csrf"])
                except urllib.error.HTTPError as error:
                    assert error.code in (400, 409), error.code
                else:
                    raise AssertionError("An unconfigured USB target must be refused")
                assert request("/api/jobs") in ([], {"jobs": []})
                print(f"Container smoke passed: {version}; real ISO inspection/extraction, SHA-256, HTTP and no-device protection")
            except BaseException:
                log.flush()
                log.seek(0)
                print(log.read(), file=sys.stderr)
                raise
            finally:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)


if __name__ == "__main__":
    main()
