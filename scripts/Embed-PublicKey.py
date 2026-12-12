"""Run ONLY on the administrator's Windows account. Export no private data."""
from pathlib import Path
import os
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.services import config, signing, bundled_trust


def main():
    repo = config.repo_identity(config.load_settings())
    if repo != bundled_trust.TRUSTED_REPO:
        raise SystemExit('Wrong configured repository; refusing to embed a key.')
    # load_private fails if missing. Never generate or replace an existing key.
    public = signing.encode(signing.public_bytes(signing.load_private()))
    signing.fingerprint(public)
    existing = bundled_trust.TRUSTED_PUBLIC_KEY
    if existing and existing != public:
        raise SystemExit('Existing embedded key differs. Key rotation requires a separate migration.')
    path = ROOT / 'app/services/bundled_trust.py'
    content = ('"""Public trust anchor only. Generated on the administrator PC."""\n'
               f'TRUSTED_REPO = {repo!r}\nTRUSTED_PUBLIC_KEY = {public!r}\n')
    fd, temp = tempfile.mkstemp(prefix='.trust-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write(content)
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)
    print('Public key embedded:', public)
    print('SHA-256 fingerprint:', signing.fingerprint(public))
    print('No private key or PAT was exported.')


if __name__ == '__main__':
    main()
