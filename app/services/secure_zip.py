"""Validate the complete archive before extracting any member."""
import os, shutil, stat, zipfile
from pathlib import Path
from .path_security import safe_rel, under, selections, plain_path
MAX_UNPACKED=16*1024**3
MAX_ENTRIES=100_000

def manifest_paths(manifest):
    rows=manifest.get('paths')
    if not isinstance(rows,list) or not rows: raise ValueError('Missing manifest paths')
    if any(not isinstance(row,dict) or row.get('mode')!='replace' for row in rows): raise ValueError('Unsupported manifest path mode')
    return selections(row['path'] for row in rows)

def extract(zip_path, destination, manifest, log=print, cancelled=lambda:False, progress=None):
    paths=manifest_paths(manifest); allowed=[x.casefold() for x in paths]
    root=plain_path(destination); root.mkdir(parents=True,exist_ok=False)
    with zipfile.ZipFile(zip_path) as z:
        infos=z.infolist()
        if len(infos)>MAX_ENTRIES or sum(x.file_size for x in infos)>MAX_UNPACKED: raise ValueError('ZIP exceeds extraction limits')
        if shutil.disk_usage(root).free < sum(x.file_size for x in infos): raise RuntimeError('Insufficient free space to extract ZIP')
        names={}; explicit=set(); planned=[]
        for info in infos:
            raw=info.orig_filename
            if '\x00' in raw: raise ValueError('Null in ZIP path')
            rel=safe_rel(raw[:-1] if raw.endswith('/') else raw); low=rel.casefold()
            mode=(info.external_attr>>16)&0xffff
            if stat.S_IFMT(mode) not in (0,stat.S_IFREG,stat.S_IFDIR) or info.flag_bits&1 or info.external_attr&0x400: raise ValueError(f'Unsafe ZIP member: {rel}')
            if not any(low==p or low.startswith(p+'/') or (info.is_dir() and p.startswith(low+'/')) for p in allowed): raise ValueError(f'Unexpected ZIP member: {rel}')
            if low in explicit: raise ValueError(f'Duplicate ZIP member: {rel}')
            explicit.add(low)
            parts=rel.split('/')
            for i in range(1,len(parts)+1):
                name='/'.join(parts[:i]); key=name.casefold(); kind='dir' if i<len(parts) or info.is_dir() else 'file'
                if key in names and names[key]!=(name,kind): raise ValueError(f'ZIP path collision: {name}')
                names[key]=(name,kind)
            planned.append((info,rel))
        for p in paths:
            if p.casefold() not in names or names[p.casefold()][0]!=p: raise ValueError(f'Selected path missing or case mismatched: {p}')
        total=sum(i.file_size for i,_ in planned); done=0
        for info,rel in planned:
            if cancelled(): raise RuntimeError('Cancelled')
            target=under(root,rel)
            if info.is_dir(): target.mkdir(parents=True,exist_ok=True); continue
            target.parent.mkdir(parents=True,exist_ok=True)
            with z.open(info) as source, open(target,'xb') as output:
                while True:
                    if cancelled(): raise RuntimeError('Cancelled')
                    data=source.read(1024*1024)
                    if not data: break
                    output.write(data); done+=len(data)
                    if progress and total: progress(done/total)
        log('[EXTRACT] Archive validated and extracted.')
