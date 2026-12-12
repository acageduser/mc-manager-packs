@echo off
setlocal EnableExtensions DisableDelayedExpansion
title MinecraftManager - Standalone Build
cd /d "%~dp0" || exit /b 1
set "MODE=%~1"
if not defined MODE set "MODE=onefile"
if /i "%MODE%"=="onefile" goto modeok
if /i "%MODE%"=="onefolder" goto modeok
if /i "%MODE%"=="debug" goto modeok
echo Usage: build.bat [onefile^|onefolder^|debug]
goto fail
:modeok
set "PY=%CD%\.venv-build\Scripts\python.exe"
set "PYTHONHOME="
set "PYTHONPATH="
set "PYTHONNOUSERSITE=1"
if not exist "app\main.py" goto missing
if not exist "app\ui\main_window.py" goto missing
if not exist "app\services\" goto missing
if not exist "requirements.txt" goto missing

echo === [1/6] Fresh Python 3.12 x64 environment ===
call :findpython
if not errorlevel 1 goto makeenv
if defined MCMAN_CI goto nopython
where winget.exe >nul 2>&1 || goto nopython
echo Python 3.12 x64 was not found. WinGet can install it for your account.
echo Python 3.12 Windows installers are no longer receiving upstream security fixes.
echo This retains compatibility with the current project. Prefer a patched build PC.
choice /c YN /n /m "Install Python 3.12 x64 using WinGet? [Y/N] "
if errorlevel 2 goto nopython
if not errorlevel 1 goto nopython
winget install --id Python.Python.3.12 --exact --source winget --architecture x64 --scope user --accept-source-agreements --accept-package-agreements || goto nopython
call :findpython || goto nopython
:makeenv
%BASEPY% -m venv --clear ".venv-build" || goto fail
:checkpython
"%PY%" -c "import sys,sysconfig; assert sys.version_info[:2]==(3,12) and sysconfig.get_platform()=='win-amd64', 'Python 3.12 x64 required'; print(sys.version)" || goto nopython

echo === [2/6] Install and verify dependencies ===
"%PY%" -m pip install --upgrade pip || goto fail
"%PY%" -m pip install -r requirements.txt "pyinstaller>=6,<7" || goto fail
"%PY%" -m pip check || goto fail
"%PY%" -c "import PySide6,shiboken6,requests,win32crypt,appdirs,cryptography,psutil; from PySide6 import QtCore,QtGui,QtWidgets; print('Verified PySide6', PySide6.__version__)" || goto fail
"%PY%" -m pip freeze > build-dependencies.txt || goto fail

echo === [3/6] Check application imports ===
"%PY%" -c "from app.services import bundled_trust, signing; assert bundled_trust.TRUSTED_REPO == 'acageduser/mc-manager-packs'; print('Bundled public key SHA-256:', signing.fingerprint(bundled_trust.TRUSTED_PUBLIC_KEY))" || goto nokey
if not exist "app\__init__.py" type nul > "app\__init__.py"
if not exist "app\ui\__init__.py" type nul > "app\ui\__init__.py"
if not exist "app\services\__init__.py" type nul > "app\services\__init__.py"
"%PY%" -c "import app.ui.main_window; print('Main window import verified')" || goto fail

"%PY%" -m unittest discover -s tests -v || goto fail

echo === [4/6] Build standalone application ===
set "ICON="
if exist "assets\app.ico" set "ICON=--icon=assets\app.ico"
set "FORMAT=--onefile --windowed"
set "OUT=dist\MinecraftManager.exe"
if /i "%MODE%"=="onefolder" set "FORMAT=--onedir --windowed"
if /i "%MODE%"=="onefolder" set "OUT=dist\MinecraftManager\MinecraftManager.exe"
if /i "%MODE%"=="debug" set "FORMAT=--onefile --console --debug=imports"
"%PY%" -m PyInstaller --noconfirm --clean --noupx --name MinecraftManager %FORMAT% %ICON% --paths . --hidden-import app.ui.main_window --collect-submodules app.ui --collect-submodules app.services --hidden-import PySide6 --hidden-import PySide6.QtCore --hidden-import PySide6.QtGui --hidden-import PySide6.QtWidgets --hidden-import shiboken6 --hidden-import win32crypt --hidden-import requests --hidden-import appdirs app\main.py || goto fail
if not exist "%OUT%" goto fail

echo === [5/6] Check packaged libraries ===
set "CONTENTS=build\MinecraftManager-bundle-contents.txt"
if /i "%MODE%"=="onefolder" goto foldercheck
"%CD%\.venv-build\Scripts\pyi-archive_viewer.exe" -r -b "%OUT%" > "%CONTENTS%" || goto fail
goto checkcontents
:foldercheck
dir /s /b "dist\MinecraftManager" > "%CONTENTS%" || goto fail
:checkcontents
for %%F in (QtCore.pyd QtGui.pyd QtWidgets.pyd Qt6Core.dll Qt6Gui.dll Qt6Widgets.dll qwindows.dll win32crypt.pyd python312.dll) do (
    findstr /i /l /c:"%%F" "%CONTENTS%" >nul || (
        echo ERROR: Missing bundle component: %%F
        goto fail
    )
)

echo === [6/6] Packaged executable smoke test ===
if exist "build\smoke.json" del /q "build\smoke.json"
start "" /wait "%OUT%" --smoke-test "%CD%\build\smoke.json"
if errorlevel 1 goto fail
"%PY%" -c "import json; assert json.load(open('build/smoke.json'))['ok']" || goto fail
echo Build complete.
echo Output: "%CD%\%OUT%"
echo Bundle contents: "%CD%\%CONTENTS%"
if /i "%MODE%"=="onefolder" echo Distribute the entire MinecraftManager folder, not just its EXE.
if /i "%MODE%"=="debug" echo Debug build: do not distribute as the final release.
certutil -hashfile "%OUT%" SHA256
if not defined MCMAN_CI start "" explorer.exe "%CD%\dist" 2>nul
if not defined MCMAN_CI pause
exit /b 0
:findpython
set "BASEPY="
py -3.12-64 -c "import sys,sysconfig; assert sys.version_info[:2]==(3,12) and sysconfig.get_platform()=='win-amd64'" >nul 2>&1
if errorlevel 1 goto directpython
set "BASEPY=py -3.12-64"
exit /b 0
:directpython
if not exist "%LocalAppData%\Programs\Python\Python312\python.exe" exit /b 1
"%LocalAppData%\Programs\Python\Python312\python.exe" -c "import sys,sysconfig; assert sys.version_info[:2]==(3,12) and sysconfig.get_platform()=='win-amd64'" || exit /b 1
set BASEPY="%LocalAppData%\Programs\Python\Python312\python.exe"
exit /b 0
:nokey
echo ERROR: Bundled public key is missing or invalid.
echo Administrator: run scripts\Embed-PublicKey.py using the existing build environment first.
goto fail
:missing
echo ERROR: Place this script in the project root with app and requirements.txt.
goto fail
:nopython
echo ERROR: Python 3.12 x64 unavailable or installation failed.
echo Install it using the official Python installer or WinGet, then reopen CMD and retry.
echo https://www.python.org/downloads/windows/
goto fail
:fail
echo BUILD FAILED. Do not distribute files from dist until all checks pass.
if not defined MCMAN_CI pause
exit /b 1
