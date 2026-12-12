"""Long-path regression tests; Windows runs exercise actual NTFS operations."""
import json
import os
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
from app.services import config, minecraft as mc, path_security as paths, secure_zip


class WindowsPathTests(unittest.TestCase):
    def test_drive_path(self):
        raw = 'C:\\Users\\Lex\\AppData\\Roaming\\.minecraft\\mods\\a.jar'
        expected = '\\\\?\\' + raw
        self.assertEqual(paths.windows_extended_path(raw), expected)
        self.assertEqual(paths.windows_extended_path(expected), expected)
        self.assertEqual(paths.windows_display_path(expected), raw)

    def test_unc_path(self):
        raw = '\\\\server\\share\\minecraft\\mods\\a.jar'
        expected = '\\\\?\\UNC\\' + raw[2:]
        self.assertEqual(paths.windows_extended_path(raw), expected)
        self.assertEqual(paths.windows_extended_path(expected), expected)
        self.assertEqual(paths.windows_display_path(expected), raw)

    def test_windows_normalization(self):
        self.assertEqual(paths.windows_extended_path('C:/a/b/../c'), '\\\\?\\C:\\a\\c')

    def test_reject_unsafe_filesystem_paths(self):
        for bad in ('relative', 'C:relative', '\\\\.\\PhysicalDrive0',
                    '\\\\?\\GLOBALROOT\\Device\\HarddiskVolume1', 'C:\\dir\\NUL.txt',
                    'C:\\dir\\file. ', 'C:\\dir\\stream:alt', '\\\\server'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                paths.windows_extended_path(bad)


class LongPathTransactionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=paths.filesystem_path(tempfile.gettempdir()))
        self.addCleanup(self.temp.cleanup)
        self.base = paths.filesystem_path(self.temp.name)
        self.root = self.base / 'minecraft'
        self.root.mkdir()
        for obj, name, value in ((config, 'SETTINGS_FILE', str(self.base/'settings.json')),
                                 (config, 'SETTINGS_DIR', str(self.base)),
                                 (mc, 'require_closed', lambda: None)):
            p = patch.object(obj, name, value); p.start(); self.addCleanup(p.stop)
        s = config.defaults(); s.update(minecraft_path=paths.display_path(self.root), keep_backups=3, last_applied_version='old')
        config.save_settings(s)
        self.rel = 'shaderpacks/' + '/'.join(['nested_'+'x'*55]*5) + '/glowItemFrame.glsl'
        self.manifest = {'version':'new','sha256':'a'*64,'paths':[{'path':'shaderpacks','mode':'replace'}]}
        self.log = lambda _: None
        self.assertGreater(len(paths.display_path(self.root/self.rel)), 300)
        self.assertLess(max(map(len,self.rel.split('/'))), 255)

    def write(self, root, content):
        target=paths.under(root,self.rel); target.parent.mkdir(parents=True,exist_ok=True); target.write_text(content,encoding='utf-8')
        return target

    def extract(self):
        z=self.base/'pack.zip'
        with zipfile.ZipFile(z,'w') as f: f.writestr(self.rel,'new')
        ex=self.base/'ex'; secure_zip.extract(z,ex,self.manifest,self.log)
        return ex

    def test_long_path_extract_update_restore_and_prune(self):
        target=self.write(self.root,'old'); ex=self.extract()
        folder=Path(mc.apply_manifest(ex,self.manifest,False,self.log))
        self.assertEqual(target.read_text(),'new')
        self.assertEqual((folder/'old'/self.rel).read_text(),'old')
        self.assertLess(len(folder.name),40)
        journal=json.loads((folder/'journal.json').read_text())
        self.assertEqual(journal['root'],paths.display_path(self.root))
        mc.restore_backup(folder.name,self.log)
        self.assertEqual(target.read_text(),'old')
        mc.prune_backups(1,self.log)
        self.assertEqual(len(mc.list_backups()),1)
        self.assertFalse(folder.exists())

    def test_legacy_backup_id_and_journal_still_restore(self):
        target=self.write(self.root,'old'); ex=self.extract()
        folder=Path(mc.apply_manifest(ex,self.manifest,False,self.log))
        legacy=folder.parent/'mcman-20261211_202519-1797038719959314400-43a09a4ab67448e1a1400b9ed4ca07ac'
        os.replace(folder,legacy)
        self.assertEqual(mc.list_backups()[0]['id'],legacy.name)
        mc.restore_backup(legacy.name,self.log)
        self.assertEqual(target.read_text(),'old')

    def test_staging_failure_leaves_existing_long_path_untouched(self):
        target=self.write(self.root,'old'); ex=self.extract()
        with patch.object(mc,'_copy',side_effect=OSError('simulated copy failure')):
            with self.assertRaises(OSError): mc.apply_manifest(ex,self.manifest,False,self.log)
        self.assertEqual(target.read_text(),'old')
        self.assertEqual(config.load_settings()['last_applied_version'],'old')
        self.assertEqual(list(mc._backups_path().iterdir()),[])

    def test_long_path_rollback(self):
        target=self.write(self.root,'old'); ex=self.extract(); real=os.replace
        def fail(src,dst):
            if Path(dst)==self.root/'shaderpacks' and 'stage' in Path(src).parts: raise OSError('simulated install failure')
            return real(src,dst)
        with patch.object(mc.os,'replace',fail):
            with self.assertRaises(OSError): mc.apply_manifest(ex,self.manifest,False,self.log)
        self.assertEqual(target.read_text(),'old')
        self.assertEqual(config.load_settings()['last_applied_version'],'old')

if __name__=='__main__': unittest.main()
