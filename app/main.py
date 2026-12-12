"""Windows desktop entry point, single-instance guard and packaged smoke test."""
import os, sys, json, tempfile, traceback
from pathlib import Path

def _prepare_sys_path():
    root=getattr(sys,'_MEIPASS',None) if getattr(sys,'frozen',False) else str(Path(__file__).resolve().parent.parent)
    if root and root not in sys.path: sys.path.insert(0,root)

def main():
    _prepare_sys_path()
    from PySide6.QtWidgets import QApplication,QMessageBox
    from PySide6.QtCore import QLockFile,QTimer
    from app.services import config
    from app.ui.main_window import MainWindow
    app=QApplication(sys.argv[:1]); app.setApplicationName('MinecraftManager')
    if '--smoke-test' in sys.argv:
        index=sys.argv.index('--smoke-test'); report=Path(sys.argv[index+1]) if len(sys.argv)>index+1 else Path(tempfile.gettempdir())/'mcman-smoke.json'
        try:
            import win32crypt,psutil
            from app.services.signing import sign,verify,encode,public_bytes
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
            key=Ed25519PrivateKey.generate(); verify(sign({'version':'test'},key,'owner/repo'),encode(public_bytes(key)),'owner/repo')
            assert win32crypt.CryptUnprotectData(win32crypt.CryptProtectData(b'test','smoke',None,None,None,0),None,None,None,0)[1]==b'test'
            list(psutil.process_iter(['name']))
            with tempfile.TemporaryDirectory() as td:
                config.SETTINGS_DIR=td; config.SETTINGS_FILE=str(Path(td)/'settings.json'); mc=Path(td)/'minecraft'; mc.mkdir()
                s=config.defaults(); s['minecraft_path']=str(mc); config.save_settings(s)
                window=MainWindow(startup=False); window.show(); QTimer.singleShot(150,app.quit); app.exec()
            report.write_text(json.dumps({'ok':True}),encoding='utf-8'); return 0
        except Exception:
            report.write_text(json.dumps({'ok':False,'traceback':traceback.format_exc()}),encoding='utf-8'); return 1
    Path(config.SETTINGS_DIR).mkdir(parents=True,exist_ok=True)
    lock=QLockFile(str(Path(config.SETTINGS_DIR)/'manager.lock')); lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        if '--silent' not in sys.argv: QMessageBox.information(None,'Minecraft Manager','Another instance is already running.')
        return 0
    s=config.load_settings(); requested='--silent' in sys.argv or s['silent_startup']; silent=bool(requested and s['auto_update'] and s['auto_close'])
    app.setQuitOnLastWindowClosed(not silent)
    window=MainWindow(silent=silent)
    if not silent: window.show()
    else: app.setQuitOnLastWindowClosed(True)
    return app.exec()

if __name__=='__main__': sys.exit(main())
