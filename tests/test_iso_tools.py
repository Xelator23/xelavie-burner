"""Real Linux CLI roundtrip without exposing or opening any physical device."""
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from app.backend import Engine, archive_tool


@unittest.skipUnless(sys.platform == "linux" and shutil.which("xorriso") and (shutil.which("7zz") or shutil.which("7z")),
                     "Linux ISO tools are exercised in the Docker/CI check")
class IsoToolTests(unittest.TestCase):
    def test_real_iso_inspection_and_safe_per_file_extraction(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            contents = root / "contents"
            isos = root / "isos"
            isos.mkdir()
            files = {"EFI/BOOT/BOOTX64.EFI": b"fixture-efi", "sources/boot.wim": b"fixture-boot",
                     "sources/install.wim": b"fixture-install", "Software/Read me.txt": b"Example program data\n"}
            for name, value in files.items():
                path = contents / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(value)
            (contents / "empty").mkdir()
            iso = isos / "fixture.iso"
            subprocess.run(["xorriso", "-as", "mkisofs", "-J", "-R", "-o", str(iso), str(contents)],
                           check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            engine = Engine(root / "data", isos)
            source = engine.inspect_source("fixture.iso")
            if not source["usb_modes"]:
                listing = subprocess.run([archive_tool(), "l", "-slt", "-ba", "--", str(iso)],
                                         capture_output=True, text=True, errors="replace")
                self.fail(f"ISO inspection: {source!r}\n7-Zip returncode={listing.returncode}\n"
                          f"STDOUT:\n{listing.stdout}\nSTDERR:\n{listing.stderr}")
            self.assertEqual(source["sha256"], hashlib.sha256(iso.read_bytes()).hexdigest())
            self.assertIn("windows-uefi", source["usb_modes"])
            self.assertIn("data", source["usb_modes"])
            self.assertEqual(source["extracted_size"], sum(map(len, files.values())))
            job = {"id": "f" * 24, "source": source, "mode": "windows-uefi", "logs": []}
            extracted = root / "extracted"
            manifest = engine._extract(job, iso, extracted)
            self.assertEqual(set(manifest), set(files))
            for name, value in files.items():
                self.assertEqual((extracted / name).read_bytes(), value)
                self.assertEqual(manifest[name]["sha256"], hashlib.sha256(value).hexdigest())
            self.assertTrue((extracted / "empty").is_dir())
            engine.shutdown()
