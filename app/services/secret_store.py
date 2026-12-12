"""Existing PAT storage format, with atomic replacement on save."""
import base64, json, os, tempfile
from pathlib import Path
from appdirs import user_data_dir

def store_path():
    p=Path(user_data_dir('MinecraftManager',appauthor=False,roaming=False)); p.mkdir(parents=True,exist_ok=True); return str(p/'secrets.json')

def save_pat(token):
    import win32crypt
    if not token: raise ValueError('Empty PAT')
    p=Path(store_path()); blob=win32crypt.CryptProtectData(token.encode('utf-8'),'gh_pat',None,None,None,0)
    fd,temp=tempfile.mkstemp(prefix='.pat-',dir=p.parent)
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as f:
            json.dump({'pat_dpapi':base64.b64encode(blob).decode('ascii')},f); f.flush(); os.fsync(f.fileno())
        os.replace(temp,p)
    finally:
        if os.path.exists(temp): os.unlink(temp)
    return str(p)

def load_pat():
    try:
        import win32crypt
        p=Path(store_path())
        if not p.is_file(): return None
        blob=base64.b64decode(json.loads(p.read_text(encoding='utf-8'))['pat_dpapi'],validate=True)
        return win32crypt.CryptUnprotectData(blob,None,None,None,0)[1].decode('utf-8')
    except Exception: return None
