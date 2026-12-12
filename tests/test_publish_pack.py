"""Offline regression tests for github_api.py; no GitHub requests are made."""
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

# Load the replacement without Windows-only configuration dependencies.
pkg = types.ModuleType('test_services')
pkg.__path__ = []
sys.modules[pkg.__name__] = pkg
config = types.ModuleType('test_services.config')
config.load_settings = lambda: {'repo_owner': 'owner', 'repo_name': 'repo'}
config.get_pat = lambda: 'test-token'
sys.modules[config.__name__] = config
spec = importlib.util.spec_from_file_location('test_services.github_api', Path(__file__).resolve().parents[1] / 'app/services/github_api.py')
api = importlib.util.module_from_spec(spec)
spec.loader.exec_module(api)


class PublishTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.zip = Path(self.tmp.name) / 'minecraft-pack.zip'
        self.zip.write_bytes(b'test zip payload')
        self.manifest = self.zip.with_name('manifest.json')
        self.manifest.write_text(json.dumps({'version': 'v1', 'asset': self.zip.name, 'sha256': api.sha256_file(str(self.zip))}), encoding='utf-8')
        self.old = {'id': 1, 'tag_name': 'v0', 'draft': False, 'prerelease': False, 'assets': []}
        self.releases = {1: self.old}
        self.latest = 1
        self.events = []
        self.logs = []
        self.progress = []
        self.fail_upload = False
        self.bad_size = False
        self.fail_publish = False
        self.ambiguous_publish = False
        self.stale_latest = False
        self.fail_delete = False
        for name, fn in {
            '_validate_signed_manifest': lambda *a: None,  # cryptographic checks tested separately
            '_list_releases': lambda *a: list(self.releases.values()),
            '_release_by_tag': lambda *a: next((r for r in self.releases.values() if r['tag_name'] == a[-1]), None),
            '_create_release': self.create,
            '_upload_asset': self.upload,
            '_get_release': lambda *a: self.releases[a[-1]],
            '_publish_release': self.publish,
            '_get_latest_release': lambda *a: self.releases[self.latest],
            '_delete_release': self.delete,
            '_delete_tag': lambda *a: self.events.append(('delete_tag', a[-1])),
        }.items():
            p = patch.object(api, name, fn)
            p.start()
            self.addCleanup(p.stop)
        p = patch.object(api.time, 'sleep', lambda _: None)
        p.start()
        self.addCleanup(p.stop)

    def create(self, owner, repo, tag, name):
        self.events.append(('create_draft', tag))
        self.releases[2] = {'id': 2, 'tag_name': tag, 'draft': True, 'prerelease': False, 'upload_url': 'fake', 'assets': []}
        return self.releases[2]

    def upload(self, url, path, name, content_type, **kwargs):
        self.events.append(('upload', name))
        if self.fail_upload and name.endswith('.zip'):
            raise RuntimeError('simulated upload failure')
        data = Path(path).read_bytes()
        asset = {'name': name, 'state': 'uploaded', 'size': len(data) + int(self.bad_size), 'digest': 'sha256:' + hashlib.sha256(data).hexdigest()}
        self.releases[2]['assets'].append(asset)
        return asset

    def publish(self, owner, repo, rid):
        self.events.append(('publish', rid))
        if self.fail_publish:
            raise RuntimeError('simulated publish failure')
        self.releases[rid]['draft'] = False
        if not self.stale_latest:
            self.latest = rid
        if self.ambiguous_publish:
            raise RuntimeError('simulated lost response')
        return self.releases[rid]

    def delete(self, owner, repo, rid):
        self.events.append(('delete_release', rid))
        if self.fail_delete and rid == 1:
            raise RuntimeError('simulated delete failure')
        del self.releases[rid]

    def run_publish(self):
        return api.publish_pack(str(self.manifest), str(self.zip), self.logs.append, self.progress.append)

    def test_success(self):
        self.assertEqual(self.run_publish(), 'v1')
        self.assertEqual(list(self.releases), [2])
        self.assertLess(self.events.index(('publish', 2)), self.events.index(('delete_release', 1)))
        self.assertEqual(self.progress[-1], 1.0)

    def test_upload_failure_preserves_old(self):
        self.fail_upload = True
        with self.assertRaises(RuntimeError): self.run_publish()
        self.assertEqual(list(self.releases), [1])
        self.assertNotIn(('delete_release', 1), self.events)

    def test_verification_failure_preserves_old(self):
        self.bad_size = True
        with self.assertRaises(RuntimeError): self.run_publish()
        self.assertEqual(list(self.releases), [1])
        self.assertNotIn(('publish', 2), self.events)

    def test_publish_failure_preserves_both(self):
        self.fail_publish = True
        with self.assertRaises(RuntimeError): self.run_publish()
        self.assertEqual(list(self.releases), [1, 2])
        self.assertTrue(self.releases[2]['draft'])

    def test_lost_publish_response_never_deletes_new(self):
        self.ambiguous_publish = True
        with self.assertRaises(RuntimeError): self.run_publish()
        self.assertEqual(list(self.releases), [1, 2])
        self.assertFalse(self.releases[2]['draft'])

    def test_latest_not_confirmed_no_cleanup(self):
        self.stale_latest = True
        with self.assertRaises(RuntimeError): self.run_publish()
        self.assertEqual(list(self.releases), [1, 2])

    def test_republish_same_version_uses_fresh_tag(self):
        self.old['tag_name'] = 'v1'
        self.assertTrue(self.run_publish().startswith('v1-'))
        self.assertEqual(list(self.releases), [2])

    def test_local_hash_mismatch_no_remote_mutation(self):
        self.zip.write_bytes(b'changed')
        with self.assertRaises(RuntimeError): self.run_publish()
        self.assertEqual(self.events, [])

    def test_size_limit_no_remote_mutation(self):
        with patch.object(api, 'GITHUB_ASSET_LIMIT', 1):
            with self.assertRaises(RuntimeError): self.run_publish()
        self.assertEqual(self.events, [])

    def test_cleanup_failure_preserves_tag(self):
        self.fail_delete = True
        self.assertEqual(self.run_publish(), 'v1')
        self.assertNotIn(('delete_tag', 'v0'), self.events)
        self.assertEqual(self.latest, 2)


if __name__ == '__main__':
    unittest.main(verbosity=2)
