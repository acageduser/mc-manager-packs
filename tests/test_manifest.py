"""Regression tests for the v0.2.0 pack builder and signed manifest."""
import hashlib
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from app.services import config, minecraft, signing


class ManifestTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.root = self.base / "minecraft"
        self.root.mkdir()
        self.out = self.base / "out"

        for target, value in (
            ("SETTINGS_DIR", str(self.base)),
            ("SETTINGS_FILE", str(self.base / "settings.json")),
        ):
            mock = patch.object(config, target, value)
            mock.start()
            self.addCleanup(mock.stop)

        guard = patch.object(minecraft, "require_closed", lambda: None)
        guard.start()
        self.addCleanup(guard.stop)

        settings = config.defaults()
        settings.update(minecraft_path=str(self.root),
                        repo_owner="owner", repo_name="repo")
        config.save_settings(settings)

        (self.root / "mods").mkdir()
        (self.root / "mods" / "example.jar").write_bytes(b"test mod")
        (self.root / "options.txt").write_text("test options", encoding="utf-8")
        (self.root / "saves").mkdir()
        (self.root / "saves" / "world.dat").write_bytes(b"private world")

    def build(self):
        archive, manifest, metadata = minecraft.build_pack(
            ["mods", "mods/example.jar", "options.txt"],
            self.out, log=lambda message: None,
            changelog="Manifest regression test",
        )
        return Path(archive), Path(manifest), metadata

    def test_manifest_matches_archive(self):
        archive, manifest, metadata = self.build()
        saved = json.loads(manifest.read_text(encoding="utf-8"))
        self.assertEqual(saved, metadata)
        self.assertEqual(saved["asset"], archive.name)
        self.assertTrue(saved["version"])
        self.assertEqual(saved["sha256"], hashlib.sha256(archive.read_bytes()).hexdigest())
        self.assertEqual(saved["changelog"], "Manifest regression test")
        self.assertEqual(saved["paths"], [
            {"path": "mods", "mode": "replace"},
            {"path": "options.txt", "mode": "replace"},
        ])
        with zipfile.ZipFile(archive) as z:
            self.assertIsNone(z.testzip())
            self.assertEqual(set(z.namelist()), {
                "mods/", "mods/example.jar", "options.txt",
            })

    def test_protected_selection_is_rejected(self):
        with self.assertRaises(ValueError):
            minecraft.build_pack(["saves"], self.out, log=lambda message: None)
        self.assertFalse((self.out / "minecraft-pack.zip").exists())
        self.assertFalse((self.out / "manifest.json").exists())
        self.assertEqual((self.root / "saves" / "world.dat").read_bytes(), b"private world")

    def test_signed_manifest_roundtrip_and_tampering(self):
        _, manifest, metadata = self.build()
        private = Ed25519PrivateKey.generate()
        public = signing.encode(signing.public_bytes(private))
        with patch.object(signing, "load_private", return_value=private):
            signed = signing.sign_file(manifest)
        saved = json.loads(manifest.read_text(encoding="utf-8"))
        self.assertEqual(saved, signed)
        self.assertEqual(saved["sha256"], metadata["sha256"])
        self.assertEqual(signing.verify(saved, public, "owner/repo"), saved)
        saved["changelog"] = "tampered"
        with self.assertRaises(RuntimeError):
            signing.verify(saved, public, "owner/repo")


if __name__ == "__main__":
    unittest.main()
