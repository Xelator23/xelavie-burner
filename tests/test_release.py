"""Publication checks never contact the network or registry in this test suite."""

import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import urllib.error

spec = importlib.util.spec_from_file_location("burner_publish", Path(__file__).resolve().parents[1] / "scripts/publish.py")
publish = importlib.util.module_from_spec(spec)
spec.loader.exec_module(publish)


class ReleaseTests(unittest.TestCase):
    def test_numeric_sequence_and_real_date(self):
        self.assertGreater(publish.version_key("0.1.0-nightly.20261204.10"),
                           publish.version_key("0.1.0-nightly.20261204.9"))
        for value in ("0.1.0-nightly.20260230.1", "0.1.0-nightly.20261204.0", "0.1.0", "0.1.0-nightly.20261204.01"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                publish.version_key(value)

    def test_older_release_cannot_move_nightly_backward(self):
        releases = [{"tag_name": "v0.1.0-nightly.20261204.2", "draft": False}]
        with patch.object(publish, "api", return_value=releases), self.assertRaisesRegex(ValueError, "neuerer"):
            publish.verify_latest_nightly("0.1.0-nightly.20261204.1")
        releases[0]["draft"] = True
        with patch.object(publish, "api", return_value=releases):
            publish.verify_latest_nightly("0.1.0-nightly.20261204.1")

    def test_private_repository_refuses_publication(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "VERSION").write_text("0.1.0-nightly.20261204.1")
            with patch.object(publish, "ROOT", root), patch.dict(os.environ, {
                "RELEASE_TAG": "v0.1.0-nightly.20261204.1",
                "GITHUB_REPOSITORY": publish.REPOSITORY,
            }), patch.object(publish, "api", return_value={"private": True, "visibility": "private"}), \
                    self.assertRaisesRegex(ValueError, "öffentlich"):
                publish.validate()

    def test_image_from_different_commit_is_never_reused(self):
        labels = {"org.opencontainers.image.version": "0.1.0-nightly.20261204.1",
                  "org.opencontainers.image.revision": "other-commit",
                  "org.opencontainers.image.source": "https://github.com/" + publish.REPOSITORY}
        with patch.object(publish.subprocess, "check_output", return_value=json.dumps(labels)), \
                self.assertRaisesRegex(ValueError, "anderen Commit"):
            publish.inspect_image("image:version", "0.1.0-nightly.20261204.1", "expected-commit", {})

    def test_registry_auth_error_does_not_mean_tag_is_missing(self):
        error = urllib.error.HTTPError("https://ghcr.io/token", 403, "Forbidden", {}, None)
        with patch.dict(os.environ, {"GH_TOKEN": "test-not-a-real-token"}), \
                patch.object(publish.urllib.request, "urlopen", side_effect=error), \
                self.assertRaises(urllib.error.HTTPError):
            publish.registry_digest("0.1.0-nightly.20261204.1")


if __name__ == "__main__":
    unittest.main()
