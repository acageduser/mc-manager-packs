# Windows PowerShell 5.1; run on a clean VM with the actual distributed EXE.
param(
    [Parameter(Mandatory=$true)][string]$Exe,
    [int]$TimeoutSeconds = 180
)
$ErrorActionPreference = 'Stop'
$exePath = (Resolve-Path -LiteralPath $Exe).Path
$report = Join-Path $env:TEMP ('mcman-smoke-' + [guid]::NewGuid() + '.json')
Write-Host "Testing $exePath"
Write-Host "Windows: $([Environment]::OSVersion.VersionString)"
Write-Host "64-bit OS: $([Environment]::Is64BitOperatingSystem)"
if (-not [Environment]::Is64BitOperatingSystem) { throw '64-bit Windows required.' }
try {
    $process = Start-Process -FilePath $exePath -ArgumentList @('--smoke-test', ('"' + $report + '"')) -PassThru
    if (-not $process.WaitForExit($TimeoutSeconds * 1000)) {
        # This is the isolated smoke-test process, not a real update.
        Stop-Process -Id $process.Id -Force -ErrorAction SilentlyContinue
        throw 'Smoke test timed out.'
    }
    if (-not (Test-Path -LiteralPath $report)) { throw "No smoke report; exit code $($process.ExitCode). Check Windows runtime or Qt startup." }
    $result = Get-Content -LiteralPath $report -Raw | ConvertFrom-Json
    if (($process.ExitCode -ne 0) -or (-not $result.ok)) { throw ($result | ConvertTo-Json -Depth 5) }
    Write-Host 'PASS: Qt window, bundled imports, Ed25519, process enumeration and DPAPI.' -ForegroundColor Green
    Get-FileHash -LiteralPath $exePath -Algorithm SHA256
} finally {
    Remove-Item -LiteralPath $report -Force -ErrorAction SilentlyContinue
}
