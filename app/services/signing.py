"""Ed25519 signatures over canonical JSON; explicitly pinned public keys."""
import base64, hashlib, json, os
from pathlib import Path
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives import serialization
from cryptography.exceptions import InvalidSignature
from . import config

def canonical(manifest):
    return json.dumps({k:v for k,v in manifest.items() if k!='signature'},
                      sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False).encode('utf-8')

def public_bytes(private):
    return private.public_key().public_bytes(serialization.Encoding.Raw,serialization.PublicFormat.Raw)

def encode(raw): return base64.b64encode(raw).decode('ascii')
def decode(value, length):
    raw=base64.b64decode(value,validate=True)
    if len(raw)!=length: raise ValueError('Invalid signing key or signature length')
    return raw

def fingerprint(value): return hashlib.sha256(decode(value,32)).hexdigest()

def _key_path(): return Path(config.SETTINGS_DIR)/'signing-key.dpapi.json'
def load_private():
    import win32crypt
    p=_key_path()
    if not p.is_file(): raise RuntimeError('Generate a signing key in Settings before publishing.')
    blob=base64.b64decode(json.loads(p.read_text(encoding='utf-8'))['private_dpapi'],validate=True)
    raw=win32crypt.CryptUnprotectData(blob,None,None,None,0)[1]
    return Ed25519PrivateKey.from_private_bytes(raw)

def generate_key():
    import win32crypt
    p=_key_path()
    if p.exists(): return encode(public_bytes(load_private()))
    private=Ed25519PrivateKey.generate()
    raw=private.private_bytes(serialization.Encoding.Raw,serialization.PrivateFormat.Raw,serialization.NoEncryption())
    blob=win32crypt.CryptProtectData(raw,'MinecraftManager signing key',None,None,None,0)
    config.atomic_json(p,{'private_dpapi':encode(blob)})
    return encode(public_bytes(private))

def sign(manifest, private, repo):
    result={**manifest,'schema_version':2,'repository':repo.casefold()}
    result.pop('signature',None)
    result['signature']=encode(private.sign(canonical(result)))
    return result

def verify(manifest, public, repo):
    if not public: raise RuntimeError('No trusted signing key. Obtain the administrator public key through a trusted channel and save it in Settings.')
    if manifest.get('schema_version')!=2 or manifest.get('repository')!=repo.casefold():
        raise RuntimeError('Unsigned, unsupported or wrong-repository manifest.')
    try:
        Ed25519PublicKey.from_public_bytes(decode(public,32)).verify(decode(manifest['signature'],64),canonical(manifest))
    except (InvalidSignature,KeyError,ValueError,TypeError) as e:
        raise RuntimeError('Manifest signature verification failed.') from e
    return manifest

def sign_file(path):
    s=config.load_settings(); key=load_private()
    p=Path(path); m=json.loads(p.read_text(encoding='utf-8'))
    m=sign(m,key,config.repo_identity(s)); config.atomic_json(p,m); return m

def verify_trusted(manifest):
    s=config.load_settings(); repo=config.repo_identity(s)
    if s.get('trusted_repo')!=repo: raise RuntimeError('Signing key is not trusted for this repository. Set it in Settings.')
    return verify(manifest,s.get('trusted_public_key'),repo)
