# Minecraft Manager 0.2.0 — Security and usability upgrade

This is a source overlay for the existing project, based on the public source and the previously working `github_api.py` publishing fix. The ZIP contains full replacement source files and new modules; it does not contain an executable, tokens, signing keys, your actual Minecraft pack, or any personal configuration.

## Install on the development machine

1. Close Minecraft Manager and Minecraft. Commit or back up the current project and retain a copy of the working executable **outside** `dist`. Do not remove your existing `out` folder or `.minecraft/Backups`.
2. Extract this ZIP into the existing project root (`M:\GitHub\mc-manager-packs`). Allow replacement of the listed source files. Do not copy the outer ZIP itself into `app`.
3. Run `build.bat` (or `build.bat debug`) from the project root. The updated build checks imports, runs offline unit tests, builds the EXE, verifies bundle contents and launches the executable in an isolated smoke-test mode. `dist\MinecraftManager.exe` is the onefile output. `build\smoke.json` is the local test report. A passing build is not proof of compatibility on every Windows computer.
4. Open the new EXE. All existing settings and PAT storage use the same paths and format; new settings are backfilled. The new version requires explicit signing trust.

## Admin: migrate to signed releases

1. Settings: use **Generate / show admin signing key**. This creates an Ed25519 key pair. The private key is stored in `%LOCALAPPDATA%\MinecraftManager\signing-key.dpapi.json` under Windows current-user DPAPI. Clicking Generate again shows the existing key, not a new key.
2. Copy the displayed **public key** and securely send it to your players (for example a known direct message or in person). They must compare the displayed SHA-256 fingerprint using a trusted channel. Do not use the potentially compromised GitHub release itself as the sole source of trust.
3. On your own PC, paste the public key into the trusted public key field, then Save Settings and confirm the fingerprint if you also want to use the User tab.
4. Admin: refresh files, confirm selection, write release notes, and **Build Pack**. Build a fresh pack rather than republishing an old manifest. A new manifest includes the package version, ZIP hash, selected paths and changelog.
5. **Publish to GitHub Release** signs the manifest, validates the signature and archive hash, creates a draft release, uploads both files, verifies their remote names, sizes, states and hashes where available, publishes the draft as latest, verifies latest, then removes prior public releases using the existing single-release policy. Existing public releases are retained on a pre-publication failure. The signed manifest uses the same asset names as before, so old clients can still parse it but will not enforce the signature.
6. Distribute the new EXE and public key to all players. Do not distribute the PAT or the private key file. DPAPI is tied to the Windows user/machine context; losing that key or Windows profile can require creating a new key and independently re-establishing trust on every player. Do not delete the signing key casually. This release does not include key export/import or automated key rotation.

## Player setup and startup

1. Close Minecraft and launch the new EXE. Settings: set your Minecraft directory, repo owner/name and paste the administrator's trusted public key. Save Settings and verify the fingerprint with your administrator. The client refuses unsigned, wrong-repository, or invalidly signed manifests.
2. Use **Check for updates** to view the signed version and release notes. **Update to Latest** downloads only when the recorded version, hash and source identity differ. **Reinstall latest** forces a download and replacement. The installed label records the last successfully applied package; it does not scan every installed file for subsequent user edits.
3. To run silently, turn on Automatic update on startup, Close after successful startup task, and Silent startup update in Settings. Windows Startup Apps can use a shortcut to the EXE (or the `--silent` argument in combination with auto-update and auto-close). A failed silent task opens the main window with its error. If no update is available it exits without downloading. Startup also checks for pending recovery before beginning other work.
4. Cancellation is cooperative. A download stops at a chunk boundary, staging stops between paths, and an installation cancellation triggers rollback. A blocked network read or file operation may delay cancellation. Closing the window during work is blocked. Auto-build and auto-publish settings still work; silent startup is intentionally player-update-only.

## File protection and recovery

- Protected top-level paths (case-insensitive): saves, screenshots, logs, crash-reports, Backups, common launcher account/profile/credential files, and usercache.json. The admin tree disables these. The builder, manifest, ZIP and installer validate paths independently. The updater rejects archive traversal, absolute paths, Windows alternate streams/device names, trailing dots/spaces, tilde names (possible 8.3 aliases), duplicate and case-colliding paths, symlinks/reparse points, unexpected members and oversized extraction. ZIP bounds: 16 GiB unpacked, 100,000 entries. GitHub asset limit: strictly below 2 GiB.
- The updater pins a single GitHub release and its two asset IDs, verifies the Ed25519 signature against the locally trusted key, then streams the ZIP and verifies its SHA-256 before extraction. A release being removed during a download can still cause failure; no mixed release is applied. Retry to fetch the new latest release.
- Minecraft must be closed for build, update and restore. Process identification uses Java command-line patterns and fails closed for inaccessible Java command lines. This is best effort; it cannot stop Minecraft from launching mid-update or cover every custom process name. Do not start Minecraft while the manager is working.
- A new update stages replacements inside `.minecraft/Backups/mcman-*` on the same volume, writes an on-disk journal, moves affected old paths into the backup, and atomically renames staged replacements into place. If an operation fails, it reverses completed moves and restores the recorded version. If a process is interrupted, pending journals are checked before the next task. Existing backup retention count is respected for **new completed** backups only. Incomplete/rolled-back journals and old-format backups are retained for manual inspection.
- Restore uses a backup's affected paths, including removing files that did not exist before that transaction. Restore creates a new undo backup. Restoring an older backup does not undo every later transaction: the installed version becomes unknown, and other paths remain as-is. Old pre-upgrade backup folders remain accessible via Open Backups Folder but are not auto-restored because they lack a transaction journal.
- Dry run downloads and validates but does not apply or create a transaction backup. Startup recovery, if required, is separate from dry run. Temporary download/extraction files are removed on normal exit or handled exceptions. Disk space is needed for ZIP, extracted content and staging; backups also consume disk. An OS crash/power loss can leave incomplete files or recovery journals; per-path moves are atomic, but an entire multi-file install is not a single filesystem transaction. Use external backups for important worlds/data.
- Signature verification proves possession of the trusted signing key; it does not prevent replay of an older legitimately signed package or protect against malware with access to the local administrator account/private key. The app does not sandbox mods.

## Verify on Windows

### Build computer

`build.bat debug`

or from the build environment: `.venv-build\Scripts\python.exe -m unittest discover -s tests -v`

### Clean Windows VM (no Python required)

Copy the produced EXE and `scripts\Test-CleanWindows.ps1` to a fresh 64-bit Windows VM. For onefolder mode, copy its entire output folder. Run in Windows PowerShell 5.1:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Test-CleanWindows.ps1 -Exe .\MinecraftManager.exe
```

This smoke test uses an isolated temporary settings directory and empty test Minecraft folder. It exercises Qt startup, Ed25519, DPAPI and process enumeration without a real update, PAT or GitHub mutation. Next, create a disposable Minecraft directory and a separate test GitHub repository, generate a signing key, publish a small package, configure a second test user with its public key and test update, skip, dry run, restore, cancellation and failed upload. Only then roll out to production. Test on each supported Windows version (at least Windows 11 and Windows 10 if still supported by your environment). Test with ordinary non-admin rights. Never test destructive operations on the only copy of a production installation.

## Local verification status

Offline Python tests ran in a Linux container with simulated GitHub calls and isolated settings, using actual cryptographic signing and filesystem operations. Windows-specific runtime, actual Qt GUI, Windows junctions, DPAPI and the packaged EXE were not exercised here. The Windows smoke test is provided to run on your build PC and clean VM. See `test-results.txt`.
