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
py -3.12-64 -m venv --clear ".venv-build"
if not errorlevel 1 goto checkpython
if not exist "%LocalAppData%\Programs\Python\Python312\python.exe" goto nopython
"%LocalAppData%\Programs\Python\Python312\python.exe" -m venv --clear ".venv-build" || goto nopython
:checkpython
"%PY%" -c "import sys,sysconfig; assert sys.version_info[:2]==(3,12) and sysconfig.get_platform()=='win-amd64', 'Python 3.12 x64 required'; print(sys.version)" || goto nopython

echo === [2/6] Install and verify dependencies ===
"%PY%" -m pip install --upgrade pip || goto fail
"%PY%" -m pip install -r requirements.txt "pyinstaller>=6,<7" || goto fail
"%PY%" -m pip check || goto fail
"%PY%" -c "import PySide6,shiboken6,requests,win32crypt,appdirs; from PySide6 import QtCore,QtGui,QtWidgets; print('Verified PySide6', PySide6.__version__)" || goto fail
"%PY%" -m pip freeze > build-dependencies.txt || goto fail

echo === [3/6] Check application imports ===
if not exist "app\__init__.py" type nul > "app\__init__.py"
if not exist "app\ui\__init__.py" type nul > "app\ui\__init__.py"
if not exist "app\services\__init__.py" type nul > "app\services\__init__.py"
"%PY%" -c "import app.ui.main_window; print('Main window import verified')" || goto fail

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

echo === [6/6] Build complete ===
echo Output: "%CD%\%OUT%"
echo Bundle contents: "%CD%\%CONTENTS%"
if /i "%MODE%"=="onefolder" echo Distribute the entire MinecraftManager folder, not just its EXE.
if /i "%MODE%"=="debug" echo Debug build: do not distribute as the final release.
certutil -hashfile "%OUT%" SHA256
start "" explorer.exe "%CD%\dist" 2>nul
pause
exit /b 0
:missing
echo ERROR: Place this script in the project root with app and requirements.txt.
goto fail
:nopython
echo ERROR: Install 64-bit Python 3.12 on the BUILD computer and retry.
echo https://www.python.org/downloads/windows/
goto fail
:fail
echo BUILD FAILED. Do not distribute files from dist until all checks pass.
pause
exit /b 1
