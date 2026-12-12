"""Local settings. Secrets remain in the existing DPAPI secret store."""
import os, json, tempfile, base64
from pathlib import Path
import appdirs
from .secret_store import save_pat, load_pat, store_path
from . import bundled_trust

APP_NAME = 'MinecraftManager'
SETTINGS_DIR = appdirs.user_data_dir(APP_NAME, appauthor=False, roaming=False)
SETTINGS_FILE = os.path.join(SETTINGS_DIR, 'settings.json')
NEVER_TOUCH = ['saves','screenshots','logs','crash-reports','Backups',
               'launcher_accounts.json','launcher_accounts_microsoft_store.json',
               'launcher_profiles.json','launcher_profiles_microsoft_store.json',
               'launcher_msa_credentials.bin','usercache.json']
DEFAULT_CHECKED = ['config','journeymap','libraries','mods','resourcepacks','shaderpacks',
                   'options.txt','optionsof.txt','optionsshaders.txt','servers.dat']

def default_minecraft_path():
    return os.path.join(os.environ['APPDATA'], '.minecraft') if os.environ.get('APPDATA') else ''

def defaults():
    s = dict(repo_owner='acageduser',repo_name='mc-manager-packs',minecraft_path=default_minecraft_path(),
        dry_run=False,keep_backups=3,telemetry_enabled=False,last_applied_version='',last_applied_sha256='',
        last_applied_source='',start_tab='user',auto_update=False,auto_close=False,auto_build=False,
        auto_publish=False,include_selected=list(DEFAULT_CHECKED),silent_startup=False,
        trusted_public_key='',trusted_repo='',bundled_trust_initialized=False)
    return _apply_bundled_trust(s)

def _apply_bundled_trust(s):
    # Only enroll once. Preserve explicit trust and subsequent user revocation.
    key = bundled_trust.TRUSTED_PUBLIC_KEY
    if not key or s.get('bundled_trust_initialized') is True:
        return s
    if len(base64.b64decode(key, validate=True)) != 32:
        raise ValueError('Invalid bundled Ed25519 public key.')
    if (repo_identity(s) == bundled_trust.TRUSTED_REPO
            and not s.get('trusted_public_key') and not s.get('trusted_repo')):
        s.update(trusted_public_key=key, trusted_repo=bundled_trust.TRUSTED_REPO)
    s['bundled_trust_initialized'] = True
    return s

def atomic_json(path, data):
    p = Path(path); p.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix='.tmp-',dir=p.parent)
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as f:
            json.dump(data,f,indent=2,ensure_ascii=False); f.flush(); os.fsync(f.fileno())
        os.replace(temp,p)
    finally:
        if os.path.exists(temp): os.unlink(temp)

def load_settings():
    p = Path(SETTINGS_FILE)
    if not p.exists():
        s=defaults(); save_settings(s); return s
    data=json.loads(p.read_text(encoding='utf-8'))
    # Do not inherit the new repository's trust into an existing custom repo.
    base = defaults()
    base.update(trusted_public_key='', trusted_repo='', bundled_trust_initialized=False)
    s = {**base, **data}
    before = dict(s)
    _apply_bundled_trust(s)
    if s != before:
        save_settings(s)
    return s

def save_settings(data): atomic_json(SETTINGS_FILE,data)
def settings_store_location(): return SETTINGS_FILE
def pat_store_location(): return store_path()
def set_pat(token): return save_pat(token)
def get_pat(): return os.environ.get('GITHUB_TOKEN') or load_pat()
def get_include_selection(): return list(load_settings()['include_selected'])
def set_include_selection(paths):
    s=load_settings(); s['include_selected']=list(paths); save_settings(s)
def repo_identity(s):
    for x in (s['repo_owner'],s['repo_name']):
        if not isinstance(x,str) or not x or x in ('.','..') or any(not (c.isascii() and (c.isalnum() or c in '-_.')) for c in x): raise ValueError('Invalid GitHub repository name.')
    return f"{s['repo_owner']}/{s['repo_name']}".casefold()
