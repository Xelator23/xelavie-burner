import copy
import io
import json
import os
from pathlib import Path
import stat
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch, Mock

from app.backend import (Engine, assigned_unraid_devices, file_identity, hash_file,
                         mount_devices, parse_archive_listing, parse_optical,
                         safe_archive_path)


LISTING = """Path = EFI/BOOT/BOOTX64.EFI
Size = 4
Attributes = A

Path = sources/boot.wim
Size = 4
Attributes = A

Path = sources/install.wim
Size = 4
Attributes = A

Path = empty
Size = 0
Attributes = D
"""

MEDIA = """Media current: DVD+R
Media status : is blank
Media blocks : 0 readable , 2295104 writable , 2295104 overall
Write speed : 5540k , 4.0xD
Write speed H: 11080k , 8.0xDVD
"""


class ParserTests(unittest.TestCase):
    def test_exact_capacity_and_native_speed_units(self):
        value = parse_optical(MEDIA)
        self.assertTrue(value["available"])
        self.assertEqual(value["size"], 2295104 * 2048)
        self.assertEqual(value["speeds"], ["4", "8"])
        self.assertEqual(parse_optical(MEDIA.replace("DVD+R", "BD-R").replace("4.0xD", "4.0xB"))["speed_unit"], "BD")

    def test_nonblank_rom_and_unknown_capacity_blocked(self):
        for value in [MEDIA.replace("is blank", "is written , is closed"),
                      MEDIA.replace("DVD+R", "DVD-ROM"),
                      MEDIA.replace("2295104 writable", "0 writable")]:
            self.assertFalse(parse_optical(value)["available"])

    def test_overwritable_profiles_never_implicitly_erased(self):
        for profile in ["DVD+RW", "DVD-RW sequential recording", "DVD-RW restricted overwrite", "DVD-RAM", "BD-RE"]:
            self.assertFalse(parse_optical(MEDIA.replace("DVD+R", profile))["available"])

    def test_archive_preserves_directories(self):
        rows = parse_archive_listing(LISTING)
        self.assertEqual(len(rows), 4)
        self.assertTrue(rows[-1]["directory"])

    def test_native_7zip_iso_directory_has_no_size(self):
        listing = "Path = EFI\nFolder = +\nSize = \nPacked Size = \nModified = 2026-12-04 00:00:00\nMode = drwxr-xr-x\nSymbolic Link = \n\nPath = EFI/boot.efi\nFolder = -\nSize = 4\nPacked Size = 4\nMode = -rw-r--r--\nSymbolic Link = \n"
        rows = parse_archive_listing(listing)
        self.assertEqual(rows[0], {"path": "EFI", "size": 0, "directory": True})
        self.assertEqual(rows[1]["size"], 4)

    def test_archive_path_traversal_and_windows_aliases_rejected(self):
        for value in ["../../etc/passwd", "/etc/passwd", "C:/Windows", "folder/../x", "a\\..\\x",
                      "NUL", "folder/CON.txt", "foo.", "foo ", "x:y", "a\nPath = /etc/x"]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                safe_archive_path(value)

    def test_archive_case_collisions_and_link_rejected(self):
        for listing in ["Path = a\nSize = 1\n\nPath = A\nSize = 2", "Path = link\nSymbolic Link = /tmp/x",
                        "Path = link\nAttributes = A lrwxrwxrwx", "Path = a\nSize = 1\n\nPath = a/b\nSize = 2"]:
            with self.subTest(listing=listing), self.assertRaises(ValueError):
                parse_archive_listing(listing)

    def test_mountinfo_fail_closed(self):
        self.assertEqual(mount_devices("23 1 8:17 / /mnt rw - ext4 /dev/sdb1 rw"), {"8:17"})
        for value in ["", "broken", "23 1 bogus / /mnt rw - ext4 /dev/sdb1 rw"]:
            with self.assertRaises(ValueError):
                mount_devices(value)

    def test_unraid_assigned_array_pool_and_flash(self):
        data = '["flash"]\ndevice="sda"\n["disk1"]\ndevice="sdg"\n["cache"]\ndevice="nvme0n1"\n'
        self.assertEqual(assigned_unraid_devices(data), {"sda", "sdg", "nvme0n1"})
        for value in ["", "not ini", '["disk1"]\ndevice=""']:
            with self.assertRaises(ValueError):
                assigned_unraid_devices(value)


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.isos = self.root / "isos"
        self.isos.mkdir()
        self.source = self.isos / "Windows.iso"
        self.source.write_bytes(b"x" * 4096)
        self.engine = Engine(self.root / "data", self.isos)
        self.target = {"id": "/dev/sr0", "kind": "optical", "name": "Test burner", "serial": "OPTICAL",
                       "available": True, "reason": "", "size": 4700372992, "media": "DVD+R", "speeds": ["4", "8"],
                       "speed_unit": "DVD", "identity": {"rdev": 2816, "serial": "OPTICAL", "size": 0}}
        self.usb = {"id": "/dev/sdz", "kind": "usb", "name": "Test USB", "serial": "USB-123", "available": True,
                    "size": 16 * 1024**3, "media": "USB", "speeds": [], "partition": "/dev/sdz1",
                    "identity": {"serial": "USB-123", "size": 16 * 1024**3, "rdev": 2288}}

    def tearDown(self):
        self.engine.shutdown()
        self.temp.cleanup()

    def inspect(self):
        def fake_run(args, **kw):
            return SimpleNamespace(stdout=LISTING if "-slt" in args else "El Torito boot img : 1 BIOS", stderr="", returncode=0)
        with patch("app.backend.archive_tool", return_value="7zz"), patch("app.backend.run", side_effect=fake_run):
            return self.engine.inspect_source("Windows.iso")

    def plan(self, **kw):
        self.inspect()
        request = {"source": "Windows.iso", "device": "/dev/sr0", "mode": "optical", **kw}
        device = self.target if request["mode"] == "optical" else self.usb
        with patch.object(self.engine, "_target", return_value=copy.deepcopy(device)), patch.object(self.engine, "_usb_permissions"):
            return self.engine.plan(request)

    def test_source_scan_real_files_only(self):
        (self.isos / "ignore.txt").write_text("hello")
        self.assertEqual([x["id"] for x in self.engine.sources()], ["Windows.iso"])

    def test_source_traversal_and_non_iso_blocked(self):
        for value in ["../Windows.iso", "/etc/a.iso", "C:/a.iso", "a\\b.iso", None, "no.iso"]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.engine._source(value)

    def test_inspection_real_checksum_and_windows_detection(self):
        value = self.inspect()
        self.assertEqual(value["sha256"], hash_file(self.source))
        self.assertEqual(value["usb_modes"], ["windows-uefi", "data"])
        self.assertEqual(value["extracted_size"], 12)

    def test_expected_hash_mismatch_never_reaches_device(self):
        self.inspect()
        with patch.object(self.engine, "_target") as target, self.assertRaisesRegex(ValueError, "SHA-256"):
            self.engine.plan({"source": "Windows.iso", "device": "/dev/sr0", "mode": "optical", "expected_sha256": "0" * 64})
        target.assert_not_called()

    def test_speed_options_and_copy_bounds(self):
        for kwargs in [{"speed": "32"}, {"copies": 0}, {"copies": 21}, {"copies": True}, {"verify": "false"},
                       {"mode": "data", "device": "/dev/sdz", "copies": 2}]:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                self.plan(**kwargs)

    def test_undersized_media_rejected(self):
        self.target["size"] = 2048
        with self.assertRaisesRegex(ValueError, "passt nicht"):
            self.plan()

    def test_usb_plan_has_typed_serial_confirmation(self):
        result = self.plan(mode="data", device="/dev/sdz")
        self.assertEqual(result["confirmation"], "LÖSCHEN USB-123")
        self.assertEqual(result["copies"], 1)

    def test_plan_wrong_expired_and_reused_confirmation(self):
        result = self.plan()
        with self.assertRaises(ValueError):
            self.engine.start(result["token"], "NO")
        self.engine._plans[result["token"]]["expires"] = time.time() - 1
        with self.assertRaises(ValueError):
            self.engine.start(result["token"], "START")
        result = self.plan()
        with patch("app.backend.threading.Thread"):
            job = self.engine.start(result["token"], "START")
        self.assertEqual(job["status"], "queued")
        self.engine._active = None
        with self.assertRaises(ValueError):
            self.engine.start(result["token"], "START")
        self.engine._thread = None

    def test_changed_source_blocks_before_device(self):
        result = self.plan()
        plan = self.engine._plans[result["token"]]
        self.source.write_bytes(b"y" * 4096)
        with patch.object(self.engine, "_target") as target, self.assertRaisesRegex(ValueError, "verändert"):
            self.engine._validate_plan(plan)
        target.assert_not_called()

    def test_changed_device_identity_rejected(self):
        result = self.plan()
        changed = copy.deepcopy(self.target)
        changed["identity"]["serial"] = "OTHER"
        with patch.object(self.engine, "_target", return_value=changed), self.assertRaisesRegex(ValueError, "ausgetauscht"):
            self.engine._validate_plan(self.engine._plans[result["token"]])

    def test_shutdown_blocks_new_write(self):
        result = self.plan()
        self.engine._closing = True
        with self.assertRaisesRegex(ValueError, "beendet"):
            self.engine._validate_plan(self.engine._plans[result["token"]])

    def test_job_recovery_never_restarts_a_write(self):
        result = self.plan()
        with patch("app.backend.threading.Thread"):
            job = self.engine.start(result["token"], "START")
        self.engine._thread = None
        recovered = Engine(self.root / "data", self.isos)
        self.assertEqual(recovered.job(job["id"])["status"], "interrupted")
        self.assertIsNone(recovered._active)

    def test_snapshot_verified_before_burn(self):
        result = self.plan()
        plan = self.engine._plans[result["token"]]
        job = {**result, "id": "a" * 24, "logs": []}
        folder = self.root / "snapshot"
        folder.mkdir()
        with patch.object(self.engine, "_target", return_value=self.target):
            copied = self.engine._snapshot(job, plan, folder)
        self.assertEqual(hash_file(copied), result["source"]["sha256"])

    def test_optical_command_no_erase_or_shell(self):
        result = self.plan(speed="4", verify=False)
        plan = self.engine._plans[result["token"]]
        job = {**result, "id": "a" * 24, "logs": [], "copy": 1}
        with patch.object(self.engine, "_target", return_value=self.target), patch.object(self.engine, "_logged_command") as command:
            self.engine._burn(job, plan, self.source)
        args = command.call_args.args[1]
        self.assertEqual(args, ["xorriso", "-as", "cdrecord", "-v", "dev=/dev/sr0", "speed=4d", "-nopad", "-data", str(self.source)])
        self.assertFalse(any("blank=" in arg for arg in args))

    def test_busy_device_is_not_probed(self):
        self.engine._active = "busy"
        self.engine._jobs["busy"] = {"status": "running", "device": self.target}
        with patch.dict(os.environ, {"OPTICAL_DEVICES": "/dev/sr0", "USB_DEVICES": ""}), \
             patch.object(self.engine, "_lsblk", return_value=[]), patch.object(self.engine, "_optical") as probe:
            rows = self.engine.devices()
        probe.assert_not_called()
        self.assertFalse(rows[0]["available"])
        self.engine._active = None

    def test_continuation_requires_waiting_job(self):
        with self.assertRaises(ValueError):
            self.engine.continue_job("missing")

    def test_mounted_workspace_never_recursively_removed(self):
        result = self.plan(mode="data", device="/dev/sdz")
        plan = self.engine._plans[result["token"]]
        job = {**result, "id": "c" * 24, "logs": [], "results": []}
        self.engine._jobs[job["id"]] = job
        def failed_write(job, plan, iso, folder):
            (folder / "target").mkdir()
            raise ValueError("unmount failed")
        with patch.object(self.engine, "_snapshot", return_value=self.source), \
             patch.object(self.engine, "_write_usb", side_effect=failed_write), \
             patch("app.backend.os.path.ismount", return_value=True), patch("app.backend.shutil.rmtree") as remove:
            self.engine._worker(job, plan)
        remove.assert_not_called()
        self.assertEqual(job["status"], "failed")
        self.assertTrue(any("bleibt erhalten" in line for line in job["logs"]))

    def test_usb_pipeline_formats_then_copies_and_readback_verifies(self):
        result = self.plan(mode="data", device="/dev/sdz")
        plan = self.engine._plans[result["token"]]
        job = {**result, "id": "d" * 24, "logs": []}
        folder = self.root / "usb-pipeline"
        folder.mkdir()
        row = {"name": "/dev/sdz", "children": [{"name": "/dev/sdz1", "type": "part", "size": 15 * 1024**3}]}
        commands = []
        def fake_extract(job, iso, tree):
            tree.mkdir()
            (tree / "empty").mkdir()
            (tree / "data.txt").write_bytes(b"payload")
            return {"data.txt": {"size": 7, "sha256": hash_file(tree / "data.txt")}}
        def command(job, args, **kw):
            commands.append(args)
        def query(args, **kw):
            commands.append(args)
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        with patch.object(self.engine, "_extract", side_effect=fake_extract), \
             patch.object(self.engine, "_usb_permissions"), \
             patch.object(self.engine, "_validate_plan", return_value=(self.source, self.usb)), \
             patch.object(self.engine, "_logged_command", side_effect=command), \
             patch.object(self.engine, "_device_identity", return_value=self.usb["identity"]), \
             patch.object(self.engine, "_lsblk", return_value=[row]), patch.object(self.engine, "_usb", return_value=self.usb), \
             patch("app.backend.run", side_effect=query), patch("app.backend.os.sync", create=True):
            self.engine._write_usb(job, plan, self.source, folder)
        names = [args[0] for args in commands]
        self.assertEqual(names, ["sfdisk", "blockdev", "udevadm", "mkfs.exfat", "mount", "umount", "blockdev", "mount", "umount"])
        self.assertEqual((folder / "target/data.txt").read_bytes(), b"payload")
        self.assertTrue((folder / "target/empty").is_dir())
        self.assertFalse((folder / "target-mounted").exists())
        self.assertTrue(any("per SHA-256 geprüft" in line for line in job["logs"]))

    def test_bad_extraction_never_starts_usb_partitioning(self):
        result = self.plan(mode="data", device="/dev/sdz")
        job = {**result, "id": "e" * 24, "logs": []}
        with patch.object(self.engine, "_extract", side_effect=ValueError("unsafe ISO")), \
             patch.object(self.engine, "_logged_command") as writer, self.assertRaisesRegex(ValueError, "unsafe"):
            self.engine._write_usb(job, self.engine._plans[result["token"]], self.source, self.root)
        writer.assert_not_called()

    def test_logging_failure_drains_writer_and_waits_before_unlock(self):
        process = Mock()
        process.stdout = io.StringIO("Track 01: 1 of 10 MB written (fifo 100%)\nsecond line\n")
        process.wait.return_value = 0
        with patch("app.backend.subprocess.Popen", return_value=process), \
             patch.object(self.engine, "_log", side_effect=[None, OSError("data full")]), \
             self.assertRaisesRegex(OSError, "data full"):
            self.engine._logged_command({}, ["xorriso"])
        process.wait.assert_called_once()
        self.assertTrue(process.stdout.closed)

    def test_fifo_percentage_is_not_reported_as_job_progress(self):
        process = Mock()
        process.stdout = io.StringIO("fifo 100% buf 100%\nTrack 01: 2 of 10 MB written (fifo 100%)\n")
        process.wait.return_value = 0
        with patch("app.backend.subprocess.Popen", return_value=process), patch.object(self.engine, "_log"), \
             patch.object(self.engine, "_update") as update:
            self.engine._logged_command({}, ["xorriso"])
        update.assert_called_once_with({}, progress=20.0)


class UsbGuardTests(unittest.TestCase):
    def setUp(self):
        EngineTests.setUp(self)
        self.row = {"name": "/dev/sdz", "type": "disk", "size": 16 * 1024**3, "model": "Test USB", "serial": "USB-123",
                    "tran": "usb", "ro": False, "maj:min": "8:240", "mountpoints": [], "fstype": "", "label": "",
                    "children": [{"name": "/dev/sdz1", "type": "part", "size": 15 * 1024**3, "maj:min": "8:241",
                                  "mountpoints": [], "fstype": "exfat", "label": "DATA"}]}
        self.mountinfo = "23 1 0:1 / / rw - rootfs rootfs rw"
        self.assignments = '["flash"]\ndevice="sda"\n["disk1"]\ndevice="sdb"'

    tearDown = EngineTests.tearDown

    def guarded(self):
        def read_text(path, **kw):
            if str(path).endswith("mountinfo"):
                return self.mountinfo
            if str(path).endswith("swaps"):
                return "Filename\tType\tSize\tUsed\tPriority\n"
            return self.assignments
        def fake_stat(path, **kw):
            return SimpleNamespace(st_mode=stat.S_IFBLK | 0o600, st_rdev=2289 if str(path).endswith("sdz1") else 2288)
        with patch.dict(os.environ, {"USB_SERIALS": "USB-123"}), \
             patch("app.backend.Path.read_text", read_text), patch("app.backend.Path.is_dir", return_value=True), \
             patch("app.backend.Path.iterdir", return_value=iter([])), patch("app.backend.Path.exists", return_value=True), \
             patch("app.backend.Path.stat", fake_stat), patch("app.backend.os.major", lambda n: n >> 8, create=True), \
             patch("app.backend.os.minor", lambda n: n & 255, create=True), \
             patch("app.backend.os.O_NONBLOCK", 2048, create=True), \
             patch("app.backend.os.open", return_value=123) as opening, patch("app.backend.os.close"), \
             patch.object(self.engine, "_device_identity", return_value=self.usb["identity"]):
            result = self.engine._usb("/dev/sdz", [self.row])
            return result, opening.call_count

    def test_allowed_usb_permission_checks_write_no_bytes(self):
        value, opens = self.guarded()
        self.assertTrue(value["available"])
        self.assertEqual(opens, 2)

    def test_host_mounted_partition_rejected(self):
        self.mountinfo += "\n24 1 8:241 / /mnt/user rw - exfat /dev/sdz1 rw"
        with self.assertRaisesRegex(ValueError, "eingehängt"):
            self.guarded()

    def test_assigned_unmounted_unraid_disk_rejected(self):
        self.assignments += '\n["disk2"]\ndevice="sdz"'
        with self.assertRaisesRegex(ValueError, "zugewiesen"):
            self.guarded()

    def test_unraid_boot_label_rejected(self):
        self.row["children"][0]["label"] = "UNRAID"
        with self.assertRaisesRegex(ValueError, "System-"):
            self.guarded()

    def test_non_usb_and_unknown_serial_rejected(self):
        for key, value in [("tran", "sata"), ("serial", "OTHER"), ("serial", "")]:
            original = self.row[key]
            self.row[key] = value
            with self.assertRaisesRegex(ValueError, "Seriennummer"):
                self.guarded()
            self.row[key] = original

    def test_missing_first_partition_rejected_before_formatting(self):
        self.row["children"] = []
        with self.assertRaisesRegex(ValueError, "erste Partition"):
            self.guarded()

    def test_remapped_device_cannot_borrow_another_disks_serial(self):
        self.row["maj:min"] = "8:0"
        with self.assertRaisesRegex(ValueError, "Geräteknoten"):
            self.guarded()

    def test_remapped_partition_rejected(self):
        self.row["children"][0]["maj:min"] = "8:1"
        with self.assertRaisesRegex(ValueError, "Partitionsknoten"):
            self.guarded()


if __name__ == "__main__":
    unittest.main()
