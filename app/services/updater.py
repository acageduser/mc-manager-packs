"""User update orchestration: trust manifest before downloading/applying."""
import hashlib, tempfile, re
from . import config, github_api as api
from .signing import verify_trusted
from .secure_zip import extract, manifest_paths
from .minecraft import apply_manifest, recover_pending, source_identity, root_path
from .process_guard import require_closed
from .path_security import plain_path

def check_latest():
    snapshot=api.latest_snapshot(); manifest=api.read_pinned_manifest(snapshot)
    verify_trusted(manifest)
    if manifest.get('asset')!='minecraft-pack.zip' or not re.fullmatch(r'[0-9a-f]{64}',str(manifest.get('sha256',''))): raise ValueError('Invalid archive metadata.')
    if not isinstance(manifest.get('version'),str) or not manifest['version'] or len(manifest['version'])>150: raise ValueError('Invalid version.')
    manifest_paths(manifest)
    settings=config.load_settings()
    same=(settings.get('last_applied_version')==manifest['version'] and settings.get('last_applied_sha256')==manifest['sha256'] and settings.get('last_applied_source')==source_identity(settings))
    return snapshot,manifest,same

def update_latest(progress,log,cancelled,force=False):
    root_path(); recover_pending(log)
    snap,manifest,same=check_latest(); log(f"[MANIFEST] {manifest['version']} | Signature verified")
    dry=config.load_settings()['dry_run']
    if same and not force and not dry:
        log('[OK] Already up to date.'); progress(1); return {'manifest':manifest,'status':'current'}
    if not dry: require_closed()
    with tempfile.TemporaryDirectory(prefix='mcman-',dir=plain_path(tempfile.gettempdir())) as temp:
        z=api.download_pinned_pack(snap,temp,lambda p:progress(p*.6),log,cancelled)
        h=hashlib.sha256()
        with open(z,'rb') as f:
            for b in iter(lambda:f.read(1024*1024),b''):
                if cancelled(): raise RuntimeError('Cancelled')
                h.update(b)
        if h.hexdigest()!=manifest['sha256']: raise RuntimeError('ZIP SHA-256 mismatch.')
        log('[SHA256] Verified'); progress(.65)
        ex=temp+'/extracted'; extract(z,ex,manifest,log,cancelled,lambda p:progress(.65+.15*p))
        apply_manifest(ex,manifest,dry,log,cancelled,lambda p:progress(.8+.2*p))
    progress(1); return {'manifest':manifest,'status':'preview' if dry else 'updated'}
