import importlib.util, io, json, os, stat, sys, tempfile, types, unittest, zipfile
from pathlib import Path
from unittest.mock import patch
# Linux test runner lacks appdirs; Windows builds use actual dependency. Test settings are isolated.
if importlib.util.find_spec('appdirs') is None:
    stub=types.ModuleType('appdirs'); stub.user_data_dir=lambda *a,**k: tempfile.gettempdir()+'/mcman-test-unused'; sys.modules['appdirs']=stub
from app.services import config, minecraft as mc, signing, secure_zip, path_security, github_api, updater
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

class SecurityTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.base=Path(self.tmp.name)
        self.root=self.base/'minecraft'; self.root.mkdir(); self.settings=self.base/'settings.json'
        self.addCleanup(patch.stopall)
        patch.object(config,'SETTINGS_FILE',str(self.settings)).start(); patch.object(config,'SETTINGS_DIR',str(self.base)).start()
        patch.object(mc,'require_closed',lambda:None).start()
        s=config.defaults(); s['minecraft_path']=str(self.root); s['last_applied_version']='old'; s['keep_backups']=10; config.save_settings(s)
        self.key=Ed25519PrivateKey.generate(); self.pub=signing.encode(signing.public_bytes(self.key)); self.m={'version':'new','asset':'minecraft-pack.zip','sha256':'a'*64,'paths':[{'path':'mods','mode':'replace'},{'path':'options.txt','mode':'replace'}]}
        self.log=lambda x:None
    def file(self,rel,content,root=None):
        p=(root or self.root)/rel; p.parent.mkdir(parents=True,exist_ok=True); p.write_text(content,encoding='utf-8'); return p
    def archive(self,items):
        p=self.base/'pack.zip'
        with zipfile.ZipFile(p,'w') as z:
            for name,data in items: z.writestr(name,data)
        return p
    def extraction(self,items): return secure_zip.extract(self.archive(items),self.base/'ex',self.m,self.log)
    def valid(self):
        self.file('mods/old.jar','old'); self.file('saves/world','protected'); ex=self.base/'ex'; self.file('mods/new.jar','new',ex); self.file('options.txt','new options',ex); return ex
    def test_signature_valid(self):
        self.assertEqual(signing.verify(signing.sign(self.m,self.key,'owner/repo'),self.pub,'owner/repo')['version'],'new')
    def test_signature_tampered(self):
        m=signing.sign(self.m,self.key,'owner/repo'); m['sha256']='b'*64
        with self.assertRaises(RuntimeError): signing.verify(m,self.pub,'owner/repo')
    def test_wrong_key(self):
        key=signing.encode(signing.public_bytes(Ed25519PrivateKey.generate()))
        with self.assertRaises(RuntimeError): signing.verify(signing.sign(self.m,self.key,'owner/repo'),key,'owner/repo')
    def test_wrong_repo(self):
        with self.assertRaises(RuntimeError): signing.verify(signing.sign(self.m,self.key,'owner/repo'),self.pub,'owner/other')
    def test_unsigned(self):
        with self.assertRaises(RuntimeError): signing.verify(self.m,self.pub,'owner/repo')
    def test_bad_paths(self):
        for p in ['../outside','/absolute','C:/drive','mods/../x','mods/file:ads','mods/con.txt','mods/aux .txt','mods/a.','mods/a ','mods/a\\..\\x','mods/SHORT~1','SAVES/world','Backups/a','launcher_accounts.json']:
            with self.subTest(p=p),self.assertRaises(ValueError): path_security.safe_rel(p)
    def test_valid_zip(self):
        self.extraction([('mods/new.jar','new'),('options.txt','options')]); self.assertEqual((self.base/'ex/mods/new.jar').read_text(),'new')
    def test_traversal_zip(self):
        with self.assertRaises(ValueError): self.extraction([('mods/new.jar','new'),('../escape','bad'),('options.txt','ok')])
        self.assertFalse((self.base/'escape').exists()); self.assertFalse((self.base/'ex/mods/new.jar').exists())
    def test_unlisted_zip(self):
        with self.assertRaises(ValueError): self.extraction([('mods/a','x'),('options.txt','x'),('other.txt','x')])
    def test_protected_zip(self):
        with self.assertRaises(ValueError): self.extraction([('mods/a','x'),('options.txt','x'),('SAVES/a','x')])
    def test_case_collision(self):
        with self.assertRaises(ValueError): self.extraction([('mods/A','x'),('mods/a','y'),('options.txt','x')])
    def test_file_directory_collision(self):
        with self.assertRaises(ValueError): self.extraction([('mods/a','x'),('mods/a/file','y'),('options.txt','x')])
    def test_missing_selection(self):
        with self.assertRaises(ValueError): self.extraction([('mods/a','x')])
    def test_zip_symlink(self):
        info=zipfile.ZipInfo('mods/link'); info.create_system=3; info.external_attr=(stat.S_IFLNK|0o777)<<16
        with self.assertRaises(ValueError): self.extraction([(info,'../../target'),('options.txt','x')])
    def test_local_link(self):
        outside=self.base/'outside'; outside.mkdir()
        try: (self.root/'mods').symlink_to(outside,target_is_directory=True)
        except OSError: self.skipTest('Symlinks unavailable on this OS/account')
        ex=self.base/'ex'; self.file('mods/new.jar','new',ex); self.file('options.txt','new',ex)
        with self.assertRaises(ValueError): mc.apply_manifest(ex,self.m,False,self.log)
        self.assertEqual(list(outside.iterdir()),[])
    def test_update_and_restore(self):
        ex=self.valid(); folder=mc.apply_manifest(ex,self.m,False,self.log)
        self.assertFalse((self.root/'mods/old.jar').exists()); self.assertEqual((self.root/'mods/new.jar').read_text(),'new'); self.assertEqual(config.load_settings()['last_applied_version'],'new')
        self.assertEqual((self.root/'saves/world').read_text(),'protected')
        self.assertEqual(len(mc.list_backups()),1)
        mc.restore_backup(Path(folder).name,self.log)
        self.assertEqual((self.root/'mods/old.jar').read_text(),'old'); self.assertFalse((self.root/'options.txt').exists()); self.assertEqual(config.load_settings()['last_applied_version'],'old')
        self.assertEqual(len(mc.list_backups()),2)
    def test_dry_run(self):
        ex=self.valid(); mc.apply_manifest(ex,self.m,True,self.log); self.assertTrue((self.root/'mods/old.jar').exists()); self.assertFalse((self.root/'Backups').exists())
    def test_rollback(self):
        ex=self.valid(); real=os.replace
        def fail(src,dst):
            if path_security.display_path(dst)==str(self.root/'options.txt') and 'stage' in Path(src).parts: raise OSError('simulated locked file')
            return real(src,dst)
        with patch.object(mc.os,'replace',fail),self.assertRaises(OSError): mc.apply_manifest(ex,self.m,False,self.log)
        self.assertTrue((self.root/'mods/old.jar').exists()); self.assertFalse((self.root/'options.txt').exists()); self.assertEqual(config.load_settings()['last_applied_version'],'old')
    def test_interrupted_recovery(self):
        ex=self.valid(); real=os.replace
        def crash(src,dst):
            if path_security.display_path(dst)==str(self.root/'options.txt') and 'stage' in Path(src).parts: raise SystemExit('simulated process exit')
            return real(src,dst)
        with patch.object(mc.os,'replace',crash),self.assertRaises(SystemExit): mc.apply_manifest(ex,self.m,False,self.log)
        self.assertTrue((self.root/'mods/new.jar').exists()); mc.recover_pending(self.log)
        self.assertTrue((self.root/'mods/old.jar').exists()); self.assertFalse((self.root/'options.txt').exists()); self.assertEqual(config.load_settings()['last_applied_version'],'old')
        mc.recover_pending(self.log); self.assertTrue((self.root/'mods/old.jar').exists())
    def test_game_running(self):
        ex=self.valid()
        with patch.object(mc,'require_closed',side_effect=RuntimeError('Minecraft running')),self.assertRaises(RuntimeError): mc.apply_manifest(ex,self.m,False,self.log)
        self.assertTrue((self.root/'mods/old.jar').exists())
    def test_cancel_before_commit(self):
        ex=self.valid()
        with self.assertRaises(RuntimeError): mc.apply_manifest(ex,self.m,False,self.log,cancelled=lambda:True)
        self.assertTrue((self.root/'mods/old.jar').exists()); self.assertFalse((self.root/'options.txt').exists())
    def test_build_roundtrip(self):
        self.file('mods/a.jar','one'); (self.root/'mods/empty').mkdir(); self.file('options.txt','two')
        z,m,meta=mc.build_pack(['mods','options.txt','mods/a.jar'],self.base/'out',self.log,changelog='test notes')
        secure_zip.extract(z,self.base/'ex',meta,self.log); self.assertTrue((self.base/'ex/mods/empty').is_dir()); self.assertEqual(meta['changelog'],'test notes')
    def test_pinned_manifest(self):
        data=json.dumps(self.m).encode(); snap={'owner':'a','repo':'b','assets':{'manifest.json':{'id':42,'size':len(data)},'minecraft-pack.zip':{'id':99,'size':3}}}
        class Response:
            ok=True
            def __enter__(self): return self
            def __exit__(self,*args): pass
            def iter_content(self,n): return [data]
        with patch.object(github_api.requests,'get',return_value=Response()) as get:
            self.assertEqual(github_api.read_pinned_manifest(snap),self.m)
            self.assertTrue(get.call_args.args[0].endswith('/releases/assets/42'))
    def test_pinned_pack(self):
        snap={'owner':'a','repo':'b','assets':{'minecraft-pack.zip':{'id':99,'size':3}}}
        class Response:
            ok=True
            def __enter__(self): return self
            def __exit__(self,*args): pass
            def iter_content(self,n): return [b'abc']
        with patch.object(github_api.requests,'get',return_value=Response()) as get:
            p=github_api.download_pinned_pack(snap,str(self.base),log=self.log); self.assertEqual(Path(p).read_bytes(),b'abc'); self.assertTrue(get.call_args.args[0].endswith('/releases/assets/99'))
    def test_older_restore_marks_unknown(self):
        ex=self.valid(); old=mc.apply_manifest(ex,self.m,False,self.log)
        self.file('mods/new.jar','newer',ex); m=dict(self.m,version='newer')
        mc.apply_manifest(ex,m,False,self.log)
        mc.restore_backup(Path(old).name,self.log)
        self.assertEqual(config.load_settings()['last_applied_version'],'')
        self.assertTrue((self.root/'mods/old.jar').exists())
    def test_zip_size_limit(self):
        with patch.object(secure_zip,'MAX_UNPACKED',1),self.assertRaises(ValueError):
            self.extraction([('mods/a','xx'),('options.txt','x')])
    def test_cancelled_download(self):
        snap={'owner':'a','repo':'b','assets':{'minecraft-pack.zip':{'id':99,'size':3}}}
        class Response:
            ok=True
            def __enter__(self): return self
            def __exit__(self,*args): pass
            def iter_content(self,n): return [b'abc']
        with patch.object(github_api.requests,'get',return_value=Response()),self.assertRaises(RuntimeError):
            github_api.download_pinned_pack(snap,str(self.base),log=self.log,cancelled=lambda:True)
        self.assertFalse((self.base/'minecraft-pack.zip').exists())
    def test_skip_unchanged(self):
        s=config.load_settings(); s.update(last_applied_version='new',last_applied_sha256=self.m['sha256']); s['last_applied_source']=mc.source_identity(s); config.save_settings(s)
        signed=signing.sign(self.m,self.key,config.repo_identity(s)); s['trusted_public_key']=self.pub; s['trusted_repo']=config.repo_identity(s); s['last_applied_source']=mc.source_identity(s); config.save_settings(s)
        with patch.object(github_api,'latest_snapshot',return_value={}),patch.object(github_api,'read_pinned_manifest',return_value=signed):
            self.assertTrue(updater.check_latest()[2])
            with patch.object(github_api,'download_pinned_pack',side_effect=AssertionError('should not download')):
                self.assertEqual(updater.update_latest(lambda x:None,self.log,lambda:False)['status'],'current')

if __name__=='__main__': unittest.main()
