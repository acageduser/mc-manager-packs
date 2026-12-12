"""Regression tests for the built-in trust anchor and existing-user migration."""
import importlib.util
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

if 'appdirs' not in sys.modules and importlib.util.find_spec('appdirs') is None:
    stub = types.ModuleType('appdirs')
    stub.__spec__ = importlib.util.spec_from_loader('appdirs', loader=None)
    stub.user_data_dir = lambda *a, **k: tempfile.gettempdir() + '/mcman-test-unused'
    sys.modules['appdirs'] = stub

from app.services import config, signing, bundled_trust
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey


class BundledTrustTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.file = Path(self.temp.name) / 'settings.json'
        self.private = Ed25519PrivateKey.generate()
        self.public = signing.encode(signing.public_bytes(self.private))
        self.repo = 'acageduser/mc-manager-packs'
        for obj, name, value in [(config, 'SETTINGS_FILE', str(self.file)),
                                  (config, 'SETTINGS_DIR', self.temp.name),
                                  (bundled_trust, 'TRUSTED_PUBLIC_KEY', self.public),
                                  (bundled_trust, 'TRUSTED_REPO', self.repo)]:
            p = patch.object(obj, name, value)
            p.start(); self.addCleanup(p.stop)

    def legacy(self, **values):
        self.file.write_text(json.dumps(values), encoding='utf-8')
        return config.load_settings()

    def test_fresh_user(self):
        s = config.load_settings()
        self.assertEqual(s['trusted_public_key'], self.public)
        self.assertEqual(s['trusted_repo'], self.repo)
        self.assertTrue(s['bundled_trust_initialized'])
        self.assertEqual(signing.verify_trusted(signing.sign({'version': 'test'}, self.private, self.repo))['version'], 'test')

    def test_legacy_settings(self):
        s = self.legacy(trusted_public_key='', trusted_repo='', minecraft_path='my-path', auto_update=True)
        self.assertEqual(s['trusted_public_key'], self.public)
        self.assertEqual(s['minecraft_path'], 'my-path')
        self.assertTrue(s['auto_update'])
        self.assertTrue(json.loads(self.file.read_text())['bundled_trust_initialized'])

    def test_custom_repo(self):
        s = self.legacy(repo_owner='other', repo_name='repo')
        self.assertEqual(s['trusted_public_key'], '')
        self.assertEqual(s['trusted_repo'], '')
        with self.assertRaises(RuntimeError):
            signing.verify_trusted(signing.sign({'version': 'test'}, self.private, self.repo))

    def test_explicit_key_preserved(self):
        other = signing.encode(signing.public_bytes(Ed25519PrivateKey.generate()))
        s = self.legacy(trusted_public_key=other, trusted_repo=self.repo)
        self.assertEqual(s['trusted_public_key'], other)
        with self.assertRaises(RuntimeError):
            signing.verify_trusted(signing.sign({'version': 'test'}, self.private, self.repo))

    def test_explicit_clear_not_reenrolled(self):
        s = config.load_settings()
        s.update(trusted_public_key='', trusted_repo='')
        config.save_settings(s)
        self.assertEqual(config.load_settings()['trusted_public_key'], '')

    def test_no_bundled_key(self):
        with patch.object(bundled_trust, 'TRUSTED_PUBLIC_KEY', ''):
            s = config.load_settings()
            self.assertFalse(s['bundled_trust_initialized'])
            self.assertEqual(s['trusted_public_key'], '')
        self.assertEqual(config.load_settings()['trusted_public_key'], self.public)

    def test_invalid_anchor(self):
        with patch.object(bundled_trust, 'TRUSTED_PUBLIC_KEY', 'not-valid'):
            with self.assertRaises(ValueError): config.load_settings()

    def test_unsigned_and_wrong_repo_still_rejected(self):
        config.load_settings()
        for manifest in ({'version': 'test'}, signing.sign({'version': 'test'}, self.private, 'other/repo')):
            with self.assertRaises(RuntimeError): signing.verify_trusted(manifest)
