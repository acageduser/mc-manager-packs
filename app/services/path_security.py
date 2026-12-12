"""Validate Windows paths even when tests run on another OS."""
import os, re, stat, ntpath
from pathlib import Path
from .config import NEVER_TOUCH

PROTECTED={x.casefold() for x in NEVER_TOUCH}
RESERVED=re.compile(r'^(con|prn|aux|nul|com[1-9¹²³]|lpt[1-9¹²³]|conin\$|conout\$)$',re.I)

def safe_rel(value):
    if not isinstance(value,str) or not value: raise ValueError('Empty or invalid path')
    path=value.replace('\\','/')
    parts=path.split('/')
    for part in parts:
        if (not part or part in ('.','..') or part.endswith((' ','.')) or
            any(ord(c)<32 or c in '<>:"|?*' for c in part) or
            RESERVED.fullmatch(part.split('.')[0].rstrip(' ')) or '~' in part):
            raise ValueError(f'Unsafe path: {value!r}')
    if parts[0].casefold() in PROTECTED: raise ValueError(f'Protected path: {value!r}')
    return '/'.join(parts)

# Windows extended-length paths are used only for local filesystem operations.
# Archive member names are still checked by safe_rel before joining them.
_EXT = '\\\\?\\'
_UNC_EXT = _EXT + 'UNC\\'
_DEVICE = '\\\\.\\'

def windows_display_path(path):
    """Convert a supported extended DOS/UNC path back to its usual spelling."""
    p = os.fspath(path).replace('/', '\\')
    if p.casefold().startswith(_UNC_EXT.casefold()):
        p = '\\\\' + p[len(_UNC_EXT):]
    elif p.startswith(_EXT):
        p = p[len(_EXT):]
        if not re.match(r'^[A-Za-z]:\\', p):
            raise ValueError('Unsupported Windows device path')
    if p.startswith((_EXT, _DEVICE)):
        raise ValueError('Unsupported Windows device path')
    return p

def windows_extended_path(path):
    """Normalize an absolute DOS/UNC path, then add the Win32 long-path prefix."""
    p = ntpath.normpath(windows_display_path(path))
    if re.match(r'^[A-Za-z]:\\', p):
        tail = p[3:]
        prefix = _EXT
    elif p.startswith('\\\\'):
        drive, tail = ntpath.splitdrive(p)
        server_share = drive[2:].split('\\')
        if len(server_share) != 2 or any(not x or x in ('.', '..') for x in server_share):
            raise ValueError('Invalid UNC path')
        prefix = _UNC_EXT
        p = p[2:]
    else:
        raise ValueError('Windows filesystem path must be absolute')
    # Extended paths bypass Win32's usual trimming; reject ambiguous components.
    for part in tail.split('\\'):
        if part and (part.endswith((' ', '.')) or RESERVED.fullmatch(part.split('.')[0].rstrip(' ')) or any(ord(c)<32 or c in '<>:"|?*' for c in part)):
            raise ValueError(f'Unsafe Windows filesystem component: {part!r}')
    return prefix + p

def display_path(path):
    """Keep ordinary path spelling in journals, logs and Explorer links."""
    return windows_display_path(path) if os.name == 'nt' else os.fspath(path)

def filesystem_path(path):
    """Absolute path suitable for Python filesystem calls, including long paths."""
    if os.name == 'nt':
        raw = windows_display_path(path)
        # Do not send an already absolute long path through unprefixed Win32 calls.
        if not (re.match(r'^[A-Za-z]:\\', raw) or raw.startswith('\\\\')):
            raw = os.path.abspath(raw)
        return Path(windows_extended_path(raw))
    return Path(os.path.abspath(path))

def is_link(p):
    try: st=os.lstat(filesystem_path(p))
    except FileNotFoundError: return False
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st,'st_file_attributes',0)&0x400)

def plain_path(path):
    p=filesystem_path(path)
    for part in (*reversed(p.parents),p):
        if is_link(part): raise ValueError(f'Link or junction blocked: {display_path(part)}')
    return p

def under(root, rel):
    return plain_path(Path(root)/safe_rel(rel))

def _raise(error): raise error

def check_tree(p):
    p=plain_path(p)
    if p.is_dir():
        for base, dirs, files in os.walk(p,followlinks=False,onerror=_raise):
            for name in dirs+files:
                child=Path(base)/name
                if is_link(child): raise ValueError(f'Link or junction blocked: {child}')
                if not (child.is_file() or child.is_dir()): raise ValueError(f'Unsupported file: {child}')
    elif p.exists() and not p.is_file(): raise ValueError(f'Unsupported file: {p}')
    return p

def selections(values):
    seen={}
    for raw in values:
        rel=safe_rel(raw); low=rel.casefold()
        if low in seen and seen[low]!=rel: raise ValueError('Case-colliding selection')
        seen[low]=rel
    result=[]
    for low, rel in sorted(seen.items(),key=lambda item:(item[0].count('/'),item[0])):
        if not any(low.startswith(p.casefold()+'/') for p in result): result.append(rel)
    return result
