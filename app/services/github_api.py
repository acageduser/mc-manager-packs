"""GitHub release distribution for Minecraft Manager.

Publish through a fresh draft; prune old public releases only after commit.
"""
import os
import json
import time
import hashlib
from typing import Dict, Any, Optional, Callable, List
from urllib.parse import quote
from uuid import uuid4

import requests

from .config import load_settings, get_pat

UA = {"User-Agent": "MinecraftManager/1.0"}
GITHUB_ASSET_LIMIT = 2 * 1024 ** 3


# --------- Helpers ---------
def _token_or_fail() -> str:
    token = os.environ.get("GITHUB_TOKEN") or get_pat()
    if not token:
        raise RuntimeError(
            "GitHub authorization failed (no token). "
            "Save a PAT in Settings → “Save PAT (DPAPI)”, or set GITHUB_TOKEN."
        )
    return token


def _auth_headers() -> dict:
    token = os.environ.get("GITHUB_TOKEN") or get_pat()
    base = {
        **UA,
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        base["Authorization"] = f"Bearer {token}"
    return base


def _stage(progress: Optional[Callable[[float], None]], value: float):
    if progress:
        progress(max(0.0, min(1.0, value)))


def _log(log, message):
    if log:
        log(message)


def _check_response(response):
    if not response.ok:
        # Never include request headers or authorization tokens in the log.
        detail = response.text[:4000]
        token = os.environ.get("GITHUB_TOKEN") or get_pat()
        if token:
            detail = detail.replace(token, "[REDACTED]")
        raise RuntimeError(
            f"GitHub API HTTP {response.status_code}: {detail}"
        )
    return response


# --------- Read (User tab) ---------
def get_latest_manifest(progress=None, log=None):
    # Compatibility for callers that only read metadata. New updater uses a snapshot.
    from .signing import verify_trusted
    manifest = read_pinned_manifest(latest_snapshot(log))
    return verify_trusted(manifest)


def download_asset(asset_name, to_dir, progress=None, log=None):
    # Standalone asset download is intentionally not used for installation.
    if asset_name != 'minecraft-pack.zip':
        raise ValueError('Unsupported asset name')
    return download_pinned_pack(latest_snapshot(log), to_dir, progress, log)


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1024 * 1024), b""):
            h.update(b)
    return h.hexdigest()


# --------- Release helpers (Admin tab) ---------
def _release_by_tag(owner: str, repo: str, tag: str) -> Optional[dict]:
    url = f"https://api.github.com/repos/{owner}/{repo}/releases/tags/{quote(tag, safe='')}"
    r = requests.get(url, headers=_auth_headers(), timeout=60)
    if r.status_code == 404:
        return None
    return _check_response(r).json()


def _list_releases(owner: str, repo: str) -> List[dict]:
    url = f"https://api.github.com/repos/{owner}/{repo}/releases?per_page=100"
    releases = []
    while url:
        r = _check_response(requests.get(url, headers=_auth_headers(), timeout=60))
        releases.extend(r.json())
        url = r.links.get("next", {}).get("url")
    return releases


def _get_release(owner: str, repo: str, release_id: int) -> dict:
    url = f"https://api.github.com/repos/{owner}/{repo}/releases/{release_id}"
    return _check_response(requests.get(url, headers=_auth_headers(), timeout=60)).json()


def _get_latest_release(owner: str, repo: str) -> dict:
    url = f"https://api.github.com/repos/{owner}/{repo}/releases/latest"
    return _check_response(requests.get(url, headers=_auth_headers(), timeout=60)).json()


def _delete_release(owner: str, repo: str, release_id: int):
    url = f"https://api.github.com/repos/{owner}/{repo}/releases/{release_id}"
    r = requests.delete(url, headers=_auth_headers(), timeout=60)
    if r.status_code not in (204, 404):
        _check_response(r)


def _delete_tag(owner: str, repo: str, tag: str):
    if not tag:
        return
    url = f"https://api.github.com/repos/{owner}/{repo}/git/refs/tags/{quote(tag, safe='/')}"
    r = requests.delete(url, headers=_auth_headers(), timeout=60)
    if r.status_code not in (204, 404):
        _check_response(r)


def _create_release(owner: str, repo: str, tag: str, name: str, body: str = "") -> dict:
    url = f"https://api.github.com/repos/{owner}/{repo}/releases"
    payload = {
        "tag_name": tag,
        "name": name,
        "body": body,
        "draft": True,
        "prerelease": False,
    }
    return _check_response(requests.post(
        url, headers=_auth_headers(), json=payload, timeout=60
    )).json()


def _publish_release(owner: str, repo: str, release_id: int) -> dict:
    url = f"https://api.github.com/repos/{owner}/{repo}/releases/{release_id}"
    return _check_response(requests.patch(
        url, headers=_auth_headers(), timeout=60,
        json={"draft": False, "prerelease": False, "make_latest": "true"}
    )).json()


class _ProgressFile:
    """Stream a file with Content-Length and upload progress reporting."""
    def __init__(self, path: str, cb: Optional[Callable[[float], None]], start: float, end: float):
        self._f = open(path, "rb")
        self._total = os.fstat(self._f.fileno()).st_size
        self._read = 0
        self._cb = cb
        self._start = start
        self._end = end

    def __len__(self):
        return self._total

    def read(self, amt: int = 1024 * 1024):
        chunk = self._f.read(amt)
        if chunk:
            self._read += len(chunk)
            frac = self._read / self._total if self._total else 1.0
            _stage(self._cb, self._start + (self._end - self._start) * frac)
        return chunk

    def close(self):
        self._f.close()


def _upload_asset(
    upload_url_tmpl: str,
    filepath: str,
    asset_name: str,
    content_type: str,
    progress: Optional[Callable[[float], None]] = None,
    start: float = 0.0,
    end: float = 1.0,
):
    # Only used for a fresh draft. Do not delete or replace existing assets.
    upload_url = upload_url_tmpl.split("{", 1)[0]
    heads = {"Content-Type": content_type, **_auth_headers()}
    fp = _ProgressFile(filepath, progress, start, end)
    try:
        r = requests.post(upload_url, params={"name": asset_name},
                          headers=heads, data=fp, timeout=600)
        result = _check_response(r).json()
    finally:
        fp.close()
    _stage(progress, end)
    return result


def _validate_pack(manifest_path: str, zip_path: str, log=None):
    sizes = {}
    for name, path in (("manifest.json", manifest_path), ("minecraft-pack.zip", zip_path)):
        if not os.path.isfile(path):
            raise RuntimeError(f"Missing pack file: {path}")
        size = os.path.getsize(path)
        if not 0 < size < GITHUB_ASSET_LIMIT:
            raise RuntimeError(
                f"{name} is empty or exceeds GitHub's asset limit: "
                f"{size / (1024 ** 3):.4f} GiB. Each asset must be smaller than 2 GiB."
            )
        sizes[name] = size
    if sizes["manifest.json"] > 1024 * 1024:
        raise RuntimeError("Manifest exceeds 1 MiB.")
    with open(manifest_path, "rb") as f:
        raw_manifest = f.read()
    mani = json.loads(raw_manifest.decode("utf-8"))
    if not isinstance(mani, dict):
        raise RuntimeError("Manifest must be a JSON object.")
    if mani.get("asset", "minecraft-pack.zip") != "minecraft-pack.zip":
        raise RuntimeError("Manifest refers to an unexpected ZIP asset.")
    _log(log, f"[VALIDATE] ZIP size: {sizes['minecraft-pack.zip'] / (1024 ** 3):.4f} GiB")
    _log(log, "[VALIDATE] Checking local SHA-256...")
    zip_digest = sha256_file(zip_path)
    if zip_digest != str(mani.get("sha256", "")).lower():
        raise RuntimeError("Local ZIP SHA-256 does not match manifest.json. Rebuild the pack.")
    expected = {
        "manifest.json": (sizes["manifest.json"], hashlib.sha256(raw_manifest).hexdigest()),
        "minecraft-pack.zip": (sizes["minecraft-pack.zip"], zip_digest),
    }
    _log(log, "[VALIDATE] Local files verified.")
    return mani, expected


def _verify_assets(release: dict, expected: dict):
    assets = release.get("assets", [])
    for name, (size, digest) in expected.items():
        matches = [asset for asset in assets if asset.get("name") == name]
        if len(matches) != 1:
            raise RuntimeError(f"Expected exactly one uploaded asset named {name}.")
        asset = matches[0]
        if asset.get("state") != "uploaded" or asset.get("size") != size:
            raise RuntimeError(f"Asset upload verification failed: {name} (state or size mismatch).")
        remote_digest = asset.get("digest")
        if remote_digest and remote_digest.lower() != f"sha256:{digest}":
            raise RuntimeError(f"Remote SHA-256 mismatch: {name}.")


def _prune_other_releases(owner: str, repo: str, keep_tag: str,
                          log: Optional[Callable[[str], None]] = None,
                          previous_releases: Optional[List[dict]] = None):
    """Prune only public releases that existed before this publication."""
    try:
        releases = previous_releases if previous_releases is not None else _list_releases(owner, repo)
    except Exception as e:
        _log(log, f"[CLEANUP] List releases failed: {e}")
        return
    for rel in releases:
        tag = rel.get("tag_name") or ""
        if tag == keep_tag or rel.get("draft"):
            continue
        rid = rel.get("id")
        try:
            # A newer publication by another admin must stop this cleanup.
            if _get_latest_release(owner, repo).get("tag_name") != keep_tag:
                _log(log, "[CLEANUP] Latest release changed; stopping cleanup.")
                return
            _log(log, f"[CLEANUP] Deleting old release: tag '{tag}' (id {rid})")
            _delete_release(owner, repo, int(rid))
        except Exception as e:
            _log(log, f"[CLEANUP] Failed deleting release id {rid}: {e}")
            continue  # Never delete a tag if its release deletion failed.
        try:
            _delete_tag(owner, repo, tag)
        except Exception as e:
            _log(log, f"[CLEANUP] Failed deleting tag '{tag}': {e}")


def _validate_signed_manifest(mani, owner, repo):
    from .signing import load_private, encode, public_bytes, verify
    from .secure_zip import manifest_paths
    verify(mani, encode(public_bytes(load_private())), f'{owner}/{repo}')
    manifest_paths(mani)


def publish_pack(
    manifest_path: str,
    zip_path: str,
    log: Optional[Callable[[str], None]] = None,
    progress: Optional[Callable[[float], None]] = None,
) -> str:
    """Stage a new release, verify both assets, publish, then prune old releases.

    A failure before publication never removes a previous public release.
    An ambiguous publication result is left intact for inspection.
    Returns the GitHub release tag (which may have a suffix on republish).
    """
    _token_or_fail()
    s = load_settings()
    owner, repo = s["repo_owner"], s["repo_name"]
    _stage(progress, 0.02)
    mani, expected = _validate_pack(manifest_path, zip_path, log)
    _validate_signed_manifest(mani, owner, repo)
    _stage(progress, 0.08)

    previous = _list_releases(owner, repo)
    base_tag = str(mani.get("version") or time.strftime("%Y.%m.%d.%H%M"))
    occupied = {r.get("tag_name") for r in previous}
    tag = base_tag
    while tag in occupied or _release_by_tag(owner, repo, tag) is not None:
        tag = f"{base_tag}-{uuid4().hex[:12]}"
    _log(log, f"[RELEASE] Tag: {tag}")
    if tag != base_tag:
        _log(log, "[RELEASE] Existing tag preserved; using a new tag for this publication.")
    _log(log, "[RELEASE] Creating draft. Previous public release remains available.")

    release_id = None
    publish_attempted = False
    try:
        rel = (_create_release(owner, repo, tag, f"Pack v{tag}", body=str(mani["changelog"])[:12000])
               if mani.get("changelog") else _create_release(owner, repo, tag, f"Pack v{tag}"))
        if rel.get("draft") is not True or rel.get("tag_name") != tag:
            raise RuntimeError("GitHub did not return the expected draft release.")
        release_id = int(rel["id"])
        upload_url = rel["upload_url"]
        _stage(progress, 0.10)
        _log(log, "[UPLOAD] manifest.json")
        _upload_asset(upload_url, manifest_path, "manifest.json", "application/octet-stream",
                      progress=progress, start=0.10, end=0.15)
        _log(log, "[UPLOAD] minecraft-pack.zip")
        _upload_asset(upload_url, zip_path, "minecraft-pack.zip", "application/zip",
                      progress=progress, start=0.15, end=0.90)

        _log(log, "[VERIFY] Checking uploaded assets...")
        draft = _get_release(owner, repo, release_id)
        if draft.get("draft") is not True or draft.get("tag_name") != tag:
            raise RuntimeError("Release changed unexpectedly during upload.")
        _verify_assets(draft, expected)
        _stage(progress, 0.94)
        _log(log, "[VERIFY] Both assets uploaded and verified (SHA-256 where available).")

        _log(log, "[PUBLISH] Publishing verified draft as latest release...")
        publish_attempted = True
        published = _publish_release(owner, repo, release_id)
        if (published.get("id") != release_id or published.get("tag_name") != tag
                or published.get("draft") is not False or published.get("prerelease") is not False):
            raise RuntimeError("GitHub did not confirm publication of the expected release.")
        _verify_assets(published, expected)
        # Check the exact endpoint used by player clients before cleanup.
        latest = None
        for attempt in range(5):
            latest = _get_latest_release(owner, repo)
            if latest.get("id") == release_id:
                break
            if attempt < 4:
                time.sleep(1)
        if latest.get("id") != release_id or latest.get("draft") is not False:
            raise RuntimeError("New release is not confirmed as latest. Old releases retained.")
        _verify_assets(latest, expected)
    except Exception:
        if release_id is not None and not publish_attempted:
            try:
                # Recheck that the release is still a draft before deleting it.
                current = _get_release(owner, repo, release_id)
                if current.get("draft") is True and current.get("tag_name") == tag:
                    _delete_release(owner, repo, release_id)
                    _log(log, "[CLEANUP] Removed failed draft release.")
            except Exception as cleanup_error:
                _log(log, f"[CLEANUP] Failed draft retained: {cleanup_error}")
        elif publish_attempted:
            _log(log, "[WARN] Publication may have succeeded; leaving new release intact.")
        _log(log, "[SAFE] Previous public releases were not deleted.")
        raise

    _stage(progress, 0.98)
    _log(log, "[PUBLISH] New release confirmed as latest.")
    _log(log, "[CLEANUP] Removing previous public releases and their tags...")
    _prune_other_releases(owner, repo, keep_tag=tag, log=log, previous_releases=previous)
    _stage(progress, 1.0)
    _log(log, "[DONE] Published.")
    return tag

# --------- Pinned release downloads (new updater) ---------
def latest_snapshot(log=None):
    """Read release metadata once. Asset IDs are pinned to that release."""
    s = load_settings(); owner, repo = s['repo_owner'], s['repo_name']
    if not all(isinstance(x,str) and x and all(c.isalnum() or c in '-_.' for c in x) and x not in ('.','..') for x in (owner,repo)):
        raise ValueError('Invalid GitHub repository name.')
    rel = _get_latest_release(owner, repo)
    if rel.get('draft') or rel.get('prerelease'): raise RuntimeError('Unexpected non-public release.')
    assets = {}
    for a in rel.get('assets', []):
        name=a.get('name')
        if name not in ('manifest.json','minecraft-pack.zip'): continue
        if name in assets or a.get('state')!='uploaded' or not 0<int(a.get('size',0))<GITHUB_ASSET_LIMIT:
            raise RuntimeError(f'Invalid release asset: {name}')
        assets[name]={'id':int(a['id']),'size':int(a['size'])}
    if set(assets)!= {'manifest.json','minecraft-pack.zip'}: raise RuntimeError('Release does not contain both pack assets.')
    return {'owner':owner,'repo':repo,'id':int(rel['id']),'tag':str(rel['tag_name']),'assets':assets}


def _asset_response(snapshot, name):
    a=snapshot['assets'][name]
    url=f"https://api.github.com/repos/{snapshot['owner']}/{snapshot['repo']}/releases/assets/{a['id']}"
    return requests.get(url,headers={**_auth_headers(),'Accept':'application/octet-stream','Accept-Encoding':'identity'},stream=True,timeout=(15,60))


def read_pinned_manifest(snapshot):
    a=snapshot['assets']['manifest.json']; limit=1024*1024
    if a['size']>limit: raise RuntimeError('Manifest exceeds 1 MiB.')
    raw=bytearray()
    with _asset_response(snapshot,'manifest.json') as resp:
        _check_response(resp)
        for chunk in resp.iter_content(65536):
            raw.extend(chunk)
            if len(raw)>limit: raise RuntimeError('Manifest exceeds 1 MiB.')
    if len(raw)!=a['size']: raise RuntimeError('Manifest size mismatch.')
    def unique(pairs):
        d={}
        for k,v in pairs:
            if k in d: raise ValueError('Duplicate manifest JSON key')
            d[k]=v
        return d
    data=json.loads(raw.decode('utf-8'),object_pairs_hook=unique)
    if not isinstance(data,dict): raise ValueError('Invalid manifest')
    return data


def download_pinned_pack(snapshot, directory, progress=None, log=None, cancelled=lambda:False):
    from pathlib import Path
    import shutil
    a=snapshot['assets']['minecraft-pack.zip']; total=a['size']; dest=Path(directory)/'minecraft-pack.zip'
    if shutil.disk_usage(directory).free<total: raise RuntimeError('Insufficient space for download.')
    done=0; started=time.monotonic(); last=started
    try:
        with _asset_response(snapshot,'minecraft-pack.zip') as resp:
            _check_response(resp)
            with open(dest,'xb') as f:
                for chunk in resp.iter_content(1024*1024):
                    if cancelled(): raise RuntimeError('Cancelled')
                    if not chunk: continue
                    done+=len(chunk)
                    if done>total: raise RuntimeError('Download exceeds published size.')
                    f.write(chunk)
                    now=time.monotonic()
                    if now-last>=.5 or done==total:
                        rate=done/max(now-started,.001); eta=(total-done)/rate
                        _log(log,f'[DOWNLOAD] {done/1024**2:.1f}/{total/1024**2:.1f} MiB | {rate/1024**2:.2f} MiB/s | ETA {eta:.0f}s')
                        _stage(progress,done/total); last=now
        if done!=total: raise RuntimeError('Incomplete download.')
        return str(dest)
    except Exception:
        if dest.exists(): dest.unlink()
        raise
