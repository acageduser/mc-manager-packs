# Minecraft Manager

**Secure Minecraft pack distribution and configuration management for Windows.**

[![Version](https://img.shields.io/badge/version-0.2.0-blue)](https://github.com/acageduser/mc-manager-app/releases/latest)
![Platform](https://img.shields.io/badge/Windows-10%20%2F%2011%20x64-blue)
![Python](https://img.shields.io/badge/Python-3.12-3776AB)
![License](https://img.shields.io/badge/license-MIT-green)

**[Download MinecraftManager.exe](https://github.com/acageduser/mc-manager-app/releases/latest/download/MinecraftManager.exe)** · [Application releases](https://github.com/acageduser/mc-manager-app/releases/latest) · [Minecraft pack releases](https://github.com/acageduser/mc-manager-packs/releases/latest)

Minecraft Manager is a desktop application built with Python and PySide6. It allows Minecraft server administrators to select the mods, settings, resource packs, shaders, and other files their players should receive, then distribute them through GitHub Releases.

Players can keep their Minecraft installations up to date with a single click. The official executable includes the administrator's public signing key, so players do not need Python, a GitHub account, a token, or manual signing key setup.

## Why I made this

I wanted a simple way to keep a shared Minecraft setup consistent across multiple computers without asking every player to install mods and change settings by hand. I also wanted stronger safety checks than a basic file downloader: verified packages, protected personal data, backups, and recovery if an update fails.

## Quick start — players

### Requirements

- Windows 10 or Windows 11 (64-bit).
- An internet connection and enough free disk space for the package, extraction, staging, and backups.
- An existing Minecraft Java Edition installation. Minecraft, Java, and any required mod loader must be installed separately.

### Install and update

1. Open the [latest application release](https://github.com/acageduser/mc-manager-app/releases/latest).
2. Under **Assets**, download `MinecraftManager.exe` and save it in a permanent folder you can access.
3. Close Minecraft and launch the executable.
4. Open the **User** tab and click **Update to Latest**.
5. Wait for the update to finish before launching Minecraft.

The official build defaults to `acageduser/mc-manager-packs` and `%APPDATA%\.minecraft`. If you use a different Minecraft installation, change **Minecraft Path** in Settings before updating.

> **Players do not need to run `build.bat`.** Python and the required application libraries are bundled into the standalone executable. A build from unconfigured source is not a substitute for the official executable with its embedded trust key.

Existing users should replace their old executable with the new one, not overwrite their Minecraft files manually. Existing settings are retained. Blank signing settings for the default repository are enrolled automatically once; existing trusted keys are not silently replaced. Custom repositories require their own trusted public key.

### Optional: verify the executable

`SHA256SUMS.txt` is available alongside the executable when supplied with an application release. To calculate the downloaded file's SHA-256 hash, open Command Prompt in the folder containing the EXE and run:

```bat
certutil -hashfile MinecraftManager.exe SHA256
```

Compare the result with the published checksum. For stronger assurance, compare it with the checksum shared by the administrator through a separate trusted channel (such as the server's Discord announcements). A checksum alone does not authenticate the publisher if both files are replaced.

The application may trigger a Windows SmartScreen warning if it is not Authenticode-signed. Only run a copy from a source you trust. Minecraft package signatures do not sign the Windows executable.

## Features

| User | Admin | Settings |
| --- | --- | --- |
| Check for updates | Select files and folders | Configure repository and Minecraft path |
| Update or force reinstall | Build a ZIP and manifest | Store GitHub PAT with Windows DPAPI |
| Installed and available versions | Write signed release notes | Generate or view signing public key |
| Download speed and ETA | Publish with live progress | Set backup retention |
| Cancel tasks | Save or reset selections | Automatic and silent startup |
| Restore transaction backups | Safe draft-based publishing | Dry run and startup preferences |

The dark GUI uses colored action buttons, rounded corners, and consistent spacing across the User, Admin, and Settings tabs.

## How it works

```mermaid
flowchart TD
    A[Admin selects Minecraft files] --> B[Build ZIP and manifest]
    B --> C[Sign manifest with private Ed25519 key]
    C --> D[Upload assets to GitHub draft release]
    D --> E[Verify uploads and publish as latest]
    E --> F[Player checks latest signed manifest]
    F --> G{New package?}
    G -->|No| H[Already up to date]
    G -->|Yes| I[Download pinned ZIP and verify SHA-256]
    I --> J[Validate archive and stage files]
    J --> K[Back up and replace selected paths]
    K --> L{Successful?}
    L -->|Yes| M[Record installed version]
    L -->|No| N[Attempt rollback]
```

### Two repositories, two release types

| Repository | Contents | Updated when |
| --- | --- | --- |
| [`mc-manager-packs`](https://github.com/acageduser/mc-manager-packs) | Application source and Minecraft pack releases (`minecraft-pack.zip`, `manifest.json`) | Source code or shared Minecraft files change |
| [`mc-manager-app`](https://github.com/acageduser/mc-manager-app) | Standalone application releases (`MinecraftManager.exe`, `SHA256SUMS.txt`) | A new executable is distributed |

Do not publish the application EXE as a separate release in the pack repository. The pack publisher maintains a single public pack release and can remove older public releases.

## User workflow

- **Check for updates:** retrieve and verify the latest signed manifest and display its version and changelog.
- **Update to Latest:** download and install the package if the recorded version, archive hash, or source identity has changed.
- **Reinstall latest:** force a fresh download and installation even if the package is already recorded as installed.
- **Cancel:** stop an operation when it reaches a safe cancellation point. Installation cancellation attempts rollback.
- **Restore selected backup:** restore the paths affected by a completed transaction. Restoring creates its own undo backup.

The installed version is the last successfully recorded package; it does not guarantee that every installed file still matches after manual edits. Use Reinstall latest if needed.

### Automatic startup updates

In **Settings**, enable **Automatic update on startup**. For silent operation, also enable **Close after successful startup task** and **Silent startup update**. Save Settings.

Press `Win + R`, enter `shell:startup`, and place a shortcut to `MinecraftManager.exe` in that folder. Windows will launch the application when you sign in. A successful silent update or an already-current result exits automatically; a failed silent task displays the window and its error. Leave admin auto-build and auto-publish disabled on player computers.

## Administrator setup

### 1. Configure GitHub and signing

1. Open **Settings** and confirm the repository owner, repository name, and Minecraft directory.
2. Create a GitHub personal access token with the minimum required access to the pack repository (for a fine-grained token, repository Contents read/write). Save it with **Save PAT (DPAPI)**.
3. Click **Generate / show admin signing key**. This generates a key pair if one does not already exist; otherwise it loads the existing key.
4. Click **Copy admin public key**. If you also use the User tab, save this key as your trusted public key and verify the fingerprint.
5. Keep the private key and PAT on the administrator's Windows account. Do not generate a new key for each pack.

### 2. Build and publish a Minecraft pack

1. Close Minecraft and open the **Admin** tab.
2. Refresh the file tree and select only the paths you intend to distribute.
3. Enter a changelog describing the update.
4. Click **Build Pack**. This creates `out/minecraft-pack.zip` and `out/manifest.json`.
5. Click **Publish to GitHub Release**. The application signs the manifest, checks the local package, uploads both files to a draft release, verifies the uploads, publishes the release, and confirms it is latest before cleaning up older public releases.

GitHub requires each release asset to be strictly below **2 GiB (2,147,483,648 bytes)**. The package builder and publisher check this limit. Exclude unnecessary map caches, launcher libraries, personal schematics, and other large files if appropriate for your setup.

> **Selected directories are replaced, not merged.** If you select all of `mods/` or `config/`, files not in the new copy may be removed from that selected directory and moved into the transaction backup. Unselected paths are not intentionally replaced. Review packages for personal information, credentials, and files you do not have permission to redistribute.

An upload failure before publication leaves the previous public release available. If the publish result is uncertain, the updater avoids destructive cleanup. A player downloading a release that is later removed may need to retry.

### 3. Distribute the official executable

On the administrator's build computer, after generating the existing signing key, run:

```bat
.venv-build\Scripts\python.exe scripts\Embed-PublicKey.py
```

This derives and embeds only the public key into `app/services/bundled_trust.py` for `acageduser/mc-manager-packs`. It displays the public key and fingerprint and refuses to replace a different embedded key. Run it with the same Windows account that owns the signing key. Commit the generated **public-only** trust file if sharing the configured source project. Never commit the private key or PAT.

Build the onefile executable:

```bat
build.bat onefile
```

After the build, regression tests, and smoke checks succeed, generate a checksum from the project root in CMD:

```bat
powershell.exe -NoProfile -Command "$h=(Get-FileHash -LiteralPath 'dist\MinecraftManager.exe' -Algorithm SHA256).Hash.ToLower(); ($h + '  MinecraftManager.exe') | Set-Content -Encoding ASCII 'dist\SHA256SUMS.txt'"
```

Create a release in [`mc-manager-app`](https://github.com/acageduser/mc-manager-app/releases/new), using an application version tag such as `v0.2.0`. Attach only these two files:

```text
dist/
├── MinecraftManager.exe
└── SHA256SUMS.txt
```

Publish it as the latest application release. Test the executable on a separate clean Windows computer before distributing it. Share the download link and, optionally, the checksum through a trusted channel. Recalculate the checksum whenever the EXE changes. New Minecraft packs do not require a new EXE.

## Build from source — developers

This section is for developers and administrators, not regular players.

### Build requirements

- Windows 10/11 x64, Python 3.12 x64, pip, internet access, and the complete source tree.
- If Python is missing, `build.bat` offers to install it through WinGet when available. The installation requires approval. If WinGet is unavailable, install Python from [python.org](https://www.python.org/downloads/windows/) and rerun the script.
- Python 3.12 Windows binary installers are no longer receiving upstream security fixes; a future migration to a supported installer release is recommended.
- A valid public key must already be embedded in `app/services/bundled_trust.py` for this distribution build. Developers cloning the configured source need only the public key, not the administrator's private key.

From the project root, run in Command Prompt:

```bat
build.bat onefile
```

The script creates `.venv-build`, installs dependencies, checks imports, runs regression tests, packages the application, verifies bundled libraries, performs a packaged smoke test, and prints the executable SHA-256 hash. Do not distribute a build that fails these checks.

| Command | Output |
| --- | --- |
| `build.bat` or `build.bat onefile` | `dist/MinecraftManager.exe` — standalone release build |
| `build.bat onefolder` | `dist/MinecraftManager/` — distribute the entire folder |
| `build.bat debug` | `dist/MinecraftManager.exe` — console and import debugging; not the final release |

### Run from source

If developing without packaging, use an isolated Python environment:

```bat
py -3.12-64 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m app.main
```

The source application can launch before the public key is embedded, but secure player updates require a trusted key and the distribution build requires a valid bundled key.

### Run tests

```bat
.venv-build\Scripts\python.exe -m unittest discover -s tests -v
```

To test a standalone EXE on a fresh Windows system without Python, copy the EXE and `scripts/Test-CleanWindows.ps1` to the test machine. In that folder, run:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Test-CleanWindows.ps1 -Exe .\MinecraftManager.exe
```

The smoke test checks bundled Qt startup, signing, DPAPI, and process enumeration using temporary test data. It does not publish releases or modify the real Minecraft installation. Follow it with a test update and restore using a disposable Minecraft directory and test repository. Clean-machine compatibility is not guaranteed by offline tests alone.

## Security and data protection

| Protection | Description |
| --- | --- |
| Ed25519 manifest signatures | Reject unsigned, altered, or wrong-repository manifests using a trusted public key. |
| SHA-256 integrity | Verify the downloaded archive against the signed manifest before extraction. |
| Pinned release downloads | Fetch the manifest and ZIP from the same release snapshot. |
| Safe extraction | Reject traversal, unsafe Windows paths, links, duplicate or conflicting entries, and unexpected files. |
| Archive limits | Limit unpacked content to 16 GiB and archive entries to 100,000. |
| Transactional updates | Stage replacements, save a recovery journal, and attempt rollback on failure. |
| Process checks | Block file-changing operations while detected Minecraft processes are running. |
| DPAPI | Protect stored PATs and private signing keys under the local Windows user account. |
| Protected paths | Reject protected top-level paths during package building and installation. |

### Protected paths

The following top-level paths are protected, case-insensitively:

```text
saves/
screenshots/
logs/
crash-reports/
Backups/
launcher_accounts.json
launcher_accounts_microsoft_store.json
launcher_profiles.json
launcher_profiles_microsoft_store.json
launcher_msa_credentials.bin
usercache.json
```

The app does not protect every possible mod-specific credential or personal file. Administrators should inspect their selection before publishing.

### Local data

```text
%LOCALAPPDATA%\MinecraftManager\
├── settings.json             # Preferences and public trust settings
├── secrets.json              # DPAPI-encrypted GitHub PAT (admin)
└── signing-key.dpapi.json    # DPAPI-encrypted private signing key (admin)

.minecraft\Backups\           # Transaction journals and backup files
```

Keep the private key and PAT off GitHub. Closing or rebuilding the application does not reset them. DPAPI is tied to the Windows user/machine context; loss of the key or Windows account may require independently establishing a new signing key on each player computer. Automated key rotation/export is not provided.

### Backup and recovery

New completed transactions can be restored in the User tab. The default retention is three completed backups and can be changed in Settings. Older backup formats remain available through **Open Backups Folder**, but cannot be automatically restored by the new transaction system. Restoring an older transaction only restores its affected paths, not the complete historical installation.

Pending recovery journals are checked before later tasks. **Dry run (preview only)** validates the package without applying it; recovery of an already interrupted transaction is separate from dry-run behavior.

### Security limitations

- Signed packages establish authenticity relative to the trusted key. They do not prevent replay of an older valid signed package.
- Package signatures do not authenticate the executable itself or sandbox Minecraft mods.
- Malware running under the administrator's Windows account may access credentials or keys despite DPAPI storage.
- Process detection is best effort; do not launch Minecraft during build, update, or restore.
- Rollback reduces data loss risk but cannot guarantee recovery from every power loss, storage failure, or external file modification. Keep independent backups of important files.

## Project structure

```text
.
├── app/
│   ├── main.py
│   ├── version.py
│   ├── ui/
│   │   └── main_window.py
│   └── services/
│       ├── bundled_trust.py
│       ├── config.py
│       ├── github_api.py
│       ├── minecraft.py
│       ├── path_security.py
│       ├── process_guard.py
│       ├── secret_store.py
│       ├── secure_zip.py
│       ├── signing.py
│       ├── threading_worker.py
│       └── updater.py
├── assets/                     # Icons and resources, if present
├── scripts/
│   ├── Embed-PublicKey.py
│   └── Test-CleanWindows.ps1
├── tests/
│   ├── test_bundled_trust.py
│   ├── test_manifest.py
│   ├── test_publish_pack.py
│   └── test_security.py
├── build.bat
├── requirements.txt
├── .gitignore
├── LICENSE
└── README.md
```

Package files are created in `out/` at the project root when running from source, or next to the executable when packaged. Generated `.venv/`, `.venv-build/`, `build/`, `dist/`, `out/`, Python caches, and local credential files should not be committed to Git. Publish the finished EXE through application release assets instead.

## Troubleshooting

| Issue | What to do |
| --- | --- |
| `No trusted signing key` | Obtain the official configured EXE or verify and save the administrator's public key in Settings. |
| `Manifest signature verification failed` | Stop the update. Confirm the repository, signing key fingerprint, and signed release with the administrator. |
| `Generate a signing key in Settings before publishing` | Admin only: generate or load the existing key in Settings before publishing. |
| HTTP 422 during upload | Check the ZIP size and full GitHub error response. Each release asset must be below 2 GiB. |
| `Already up to date` but files are missing | Close Minecraft and use **Reinstall latest**. |
| Minecraft running or Java process cannot be inspected | Close Minecraft and related Java processes before retrying. |
| Not enough disk space | Free space for download, extraction, staging and backups. |
| `Python 3.12 x64 unavailable` | Developer only: approve WinGet installation or install the required Python version manually. |
| Missing or invalid bundled public key | Admin: embed the existing public key before building. Developers: obtain the configured source. |
| Legacy `packer.py` or `test_manifest.py` import error | Use a clean v0.2.0 source tree with the updated manifest tests rather than mixing old and new source files. |
| Build or smoke test fails | Do not distribute the output. Read the build log and use `build.bat debug` to investigate. |

## License

MIT. See [LICENSE](LICENSE).
