"""Safe pack builds, journaled installation, backup and restore."""
import json, os, shutil, time, zipfile, tempfile
from pathlib import Path
from uuid import uuid4
from .config import load_settings, save_settings, atomic_json, repo_identity
from .path_security import safe_rel, under, plain_path, check_tree, selections, display_path
from .secure_zip import manifest_paths, MAX_ENTRIES, MAX_UNPACKED
from .process_guard import require_closed

META=('last_applied_version','last_applied_sha256','last_applied_source')

def root_path():
    raw=load_settings().get('minecraft_path','').strip()
    if not raw: raise RuntimeError('Set a Minecraft directory first.')
    p=plain_path(raw)
    if not p.is_dir() or p==p.parent: raise RuntimeError('Invalid Minecraft directory.')
    return p

def _backups_path():
    p=plain_path(root_path()/'Backups'); p.mkdir(exist_ok=True); return p

def backups_dir():
    return display_path(_backups_path())

def _copy(source, target):
    source=check_tree(source); target=plain_path(target); target.parent.mkdir(parents=True,exist_ok=True)
    if source.is_dir(): shutil.copytree(source,target)
    else: shutil.copy2(source,target)

def _remove(p):
    p=check_tree(p)
    if p.is_dir(): shutil.rmtree(p)
    elif p.exists(): p.unlink()

def _state():
    s=load_settings(); return {k:s.get(k,'') for k in META}

def _write_state(data):
    s=load_settings(); s.update({k:data.get(k,'') for k in META}); save_settings(s)

def _read(folder):
    p=plain_path(folder/'journal.json'); return json.loads(p.read_text(encoding='utf-8'))

def _write(folder,j): atomic_json(plain_path(folder/'journal.json'),j)

def _backup_folder(name):
    if not isinstance(name,str) or not name.startswith('mcman-') or name!=Path(name).name or '/' in name or '\\' in name: raise ValueError('Invalid backup ID')
    return plain_path(_backups_path()/name)

def _validate_journal(j,root):
    if j.get('format')!=1 or not isinstance(j.get('root'),str) or os.path.normcase(display_path(j['root']))!=os.path.normcase(display_path(root)): raise RuntimeError('Backup belongs to another installation or is unsupported.')
    if not isinstance(j.get('entries'),list): raise RuntimeError('Invalid backup journal')
    paths=[e['path'] for e in j['entries']]
    if set(selections(paths))!=set(paths) or len(set(paths))!=len(paths): raise RuntimeError('Invalid overlapping backup paths')
    for e in j['entries']:
        if type(e.get('had_old')) is not bool or type(e.get('has_new')) is not bool: raise RuntimeError('Invalid backup journal entry')
    for p in j.get('new_parents',[]): safe_rel(p)
    return j

def _rollback(folder,j,root,log):
    _validate_journal(j,root)
    for entry in reversed(j['entries']):
        rel=entry['path']; dst=under(root,rel); old=under(folder/'old',rel); staged=under(folder/'stage',rel)
        if old.exists():
            # Old data was moved out. Remove any newly installed target, then restore it.
            _remove(dst); dst.parent.mkdir(parents=True,exist_ok=True); os.replace(old,dst)
        elif not entry['had_old'] and entry['has_new'] and not staged.exists():
            _remove(dst)
        # If old is absent for a previously existing path, either it was never moved
        # or an earlier recovery pass already restored it.
        log(f'[ROLLBACK] {rel}')
    for rel in sorted(j.get('new_parents',[]),key=lambda p:p.count('/'),reverse=True):
        p=under(root,rel)
        if p.is_dir() and not any(p.iterdir()): p.rmdir()
    _write_state(j['before']); j['status']='rolled_back'; _write(folder,j)
    log('[ROLLBACK] Previous installation state restored.')

def recover_pending(log=print):
    root=root_path(); base=_backups_path()
    for folder in sorted(base.glob('mcman-*')):
        folder=plain_path(folder)
        if not folder.is_dir(): continue
        if not (folder/'journal.json').exists():
            # An interrupted preparation can contain staged copies only. Keep for inspection.
            log(f'[WARN] Incomplete preparation retained: {folder.name}'); continue
        j=_validate_journal(_read(folder),root)
        if j.get('status')=='pending':
            require_closed(); _rollback(folder,j,root,log)

def list_backups():
    root=root_path(); result=[]
    for folder in sorted(_backups_path().glob('mcman-*'),reverse=True):
        try:
            folder=plain_path(folder); j=_validate_journal(_read(folder),root)
            if j.get('status')=='complete': result.append({'id':folder.name,'created':j['created'],'created_ns':j.get('created_ns',0),'version':j['before'].get('last_applied_version') or '(unknown)','kind':j['kind']})
        except (OSError,ValueError,KeyError,RuntimeError): continue
    return sorted(result,key=lambda b:(b['created_ns'],b['id']),reverse=True)

def prune_backups(keep_n,log=print):
    for entry in list_backups()[max(1,int(keep_n)):]:
        try: _remove(_backup_folder(entry['id'])); log(f"[PRUNE] {entry['id']}")
        except Exception as exc: log(f'[WARN] Backup pruning failed: {exc}')

def _transaction(paths, sources, after, kind, log, cancelled=lambda:False, progress=None):
    root=root_path(); require_closed(); recover_pending(log)
    paths=selections(paths)
    created_ns=time.time_ns()
    folder=_backups_path()/('mcman-'+uuid4().hex)
    before=_state(); entries=[]; new_parents=set()
    for rel in paths:
        dst=under(root,rel); check_tree(dst)
        src=sources.get(rel)
        if src is not None: check_tree(src)
        if src is not None and not Path(src).exists(): raise RuntimeError(f'Missing replacement: {rel}')
        for parent in dst.parents:
            if parent==root: break
            if parent.exists() and not parent.is_dir(): raise RuntimeError(f'Parent is not a directory: {parent}')
            if not parent.exists(): new_parents.add(parent.relative_to(root).as_posix())
        entries.append({'path':rel,'had_old':dst.exists(),'has_new':src is not None})
    folder.mkdir(); (folder/'old').mkdir(); (folder/'stage').mkdir()
    j=dict(format=1,root=display_path(root),created=time.strftime('%Y-%m-%d %H:%M:%S'),kind=kind,created_ns=created_ns,
           status='preparing',entries=entries,new_parents=sorted(new_parents),before=before,after=after)
    _write(folder,j)
    try:
        for index,entry in enumerate(entries):
            if cancelled(): raise RuntimeError('Cancelled')
            rel=entry['path']
            if entry['has_new']: _copy(Path(sources[rel]),under(folder/'stage',rel))
            if progress: progress(.5*(index+1)/len(entries))
        if cancelled(): raise RuntimeError('Cancelled')
        require_closed()
        j['status']='pending'; _write(folder,j)
    except Exception:
        # No target has been changed at this point.
        try: _remove(folder)
        except OSError as cleanup_error: log(f'[WARN] Staging cleanup failed: {cleanup_error}')
        raise
    try:
        for index,entry in enumerate(entries):
            if cancelled(): raise RuntimeError('Cancelled')
            require_closed()
            rel=entry['path']; dst=under(root,rel); old=under(folder/'old',rel); staged=under(folder/'stage',rel)
            check_tree(dst)
            if dst.exists()!=entry['had_old']: raise RuntimeError(f'Target changed during preparation: {rel}')
            if entry['had_old']:
                old.parent.mkdir(parents=True,exist_ok=True); os.replace(dst,old)
            if entry['has_new']:
                dst.parent.mkdir(parents=True,exist_ok=True); os.replace(staged,dst)
            log(f'[REPLACE] {rel}')
            if progress: progress(.5+.5*(index+1)/len(entries))
        require_closed()
        _write_state(after); j['status']='complete'; _write(folder,j)
    except Exception as exc:
        try: _rollback(folder,j,root,log)
        except Exception as recovery_error:
            raise RuntimeError(f'Installation interrupted; recovery pending in {folder.name}: {recovery_error}') from exc
        raise
    log(f'[BACKUP] {folder.name}')
    prune_backups(load_settings().get('keep_backups',3),log)
    return str(folder)

def source_identity(s=None):
    s=s or load_settings(); return repo_identity(s)+'|'+os.path.normcase(str(Path(s['minecraft_path']).absolute()))+'|'+s.get('trusted_public_key','')

def apply_manifest(extract_dir,manifest,dry_run,log,cancelled=lambda:False,progress=None):
    root=root_path(); paths=manifest_paths(manifest)
    for rel in paths:
        src=under(extract_dir,rel); check_tree(src); check_tree(under(root,rel))
        if not src.exists(): raise RuntimeError(f'Missing extracted path: {rel}')
    if dry_run:
        for rel in paths: log(f'[PREVIEW] Replace {rel}')
        return None
    after=dict(last_applied_version=manifest['version'],last_applied_sha256=manifest['sha256'],last_applied_source=source_identity())
    return _transaction(paths,{p:under(extract_dir,p) for p in paths},after,'update',log,cancelled,progress)

def restore_backup(backup_id,log=print,cancelled=lambda:False,progress=None):
    require_closed(); recover_pending(log)
    folder=_backup_folder(backup_id); j=_validate_journal(_read(folder),root_path())
    if j.get('status')!='complete': raise RuntimeError('Backup is not a completed transaction.')
    sources={e['path']:under(folder/'old',e['path']) if e['had_old'] else None for e in j['entries']}
    # Restore is itself a transaction, so restoring can be undone with its new backup.
    recent=list_backups()
    newest=bool(recent and recent[0]['id']==backup_id)
    after=j['before'] if newest else {k:'' for k in META}
    if not newest: log('[RESTORE] Older backup restores only its affected paths; installed version will be unknown.')
    return _transaction(list(sources),sources,after,'restore',log,cancelled,progress)

def build_pack(include_paths,out_dir,log,progress=None,changelog='',cancelled=lambda:False):
    mc=root_path(); require_closed(); recover_pending(log)
    out=plain_path(out_dir); out.mkdir(parents=True,exist_ok=True)
    if out==mc or mc in out.parents: raise ValueError('Output directory must be outside Minecraft.')
    paths=selections(include_paths)
    if not paths: raise ValueError('No selected paths.')
    all_files=[]; total_size=0
    for rel in paths:
        src=under(mc,rel); check_tree(src)
        if not src.exists(): raise RuntimeError(f'Selected path missing: {rel}; refresh selection.')
        if src.is_dir():
            all_files.append((src,rel+'/'))
            for base,dirs,files in os.walk(src,followlinks=False):
                for name in dirs+files:
                    p=Path(base)/name; arc=safe_rel(p.relative_to(mc).as_posix())
                    all_files.append((p,arc+'/' if p.is_dir() else arc))
        else: all_files.append((src,rel))
    for p,_ in all_files:
        if p.is_file(): total_size+=p.stat().st_size
    if len(all_files)>MAX_ENTRIES or total_size>MAX_UNPACKED: raise ValueError('Package exceeds extraction limits.')
    from .github_api import sha256_file,GITHUB_ASSET_LIMIT
    zip_path=out/'minecraft-pack.zip'; mani_path=out/'manifest.json'
    with tempfile.TemporaryDirectory(dir=out,prefix='build-') as td:
        temp=Path(td)/zip_path.name
        log(f'[BUILD] {len(all_files)} archive entries')
        with zipfile.ZipFile(temp,'w',compression=zipfile.ZIP_DEFLATED) as z:
            for i,(p,arc) in enumerate(all_files):
                if cancelled(): raise RuntimeError('Cancelled')
                plain_path(p); z.write(p,arcname=arc)
                if progress: progress(.85*(i+1)/len(all_files))
        if temp.stat().st_size>=GITHUB_ASSET_LIMIT: raise RuntimeError('ZIP is 2 GiB or larger; reduce selection.')
        digest=sha256_file(str(temp)); manifest={'version':time.strftime('%Y.%m.%d.%H%M%S')+'-'+digest[:8],
            'asset':'minecraft-pack.zip','sha256':digest,'paths':[{'path':p,'mode':'replace'} for p in paths],
            'changelog':str(changelog)[:12000]}
        os.replace(temp,zip_path); atomic_json(mani_path,manifest)
    log(f'[SHA256] {digest}'); log('[DONE] Pack built.')
    if progress: progress(1)
    return str(zip_path),str(mani_path),manifest
