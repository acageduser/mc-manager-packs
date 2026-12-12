"""Best-effort Minecraft process check. Cannot prevent a game starting later."""
import psutil

def running_minecraft():
    for p in psutil.process_iter(['name','cmdline']):
        try:
            name=(p.info['name'] or '').casefold()
            if name in ('minecraft.windows.exe','minecraft.exe'): return True
            if name in ('java.exe','javaw.exe','java','javaw'):
                args=p.info.get('cmdline')
                if not args: return True # inaccessible Java: fail closed
                text=' '.join(args).casefold()
                if any(x in text for x in ('minecraft','fabricmc','quiltmc','forge','neoforge','--gamedir','--assetindex')): return True
        except (psutil.NoSuchProcess,psutil.ZombieProcess): continue
        except psutil.AccessDenied:
            if (p.info.get('name') or '').casefold() in ('java.exe','javaw.exe','java','javaw'): return True
    return False

def require_closed():
    if running_minecraft(): raise RuntimeError('Close Minecraft (and any Minecraft Java process) before updating or restoring.')
