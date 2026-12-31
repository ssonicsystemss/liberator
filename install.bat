@echo off
rem Installs LIBERATOR+ into this folder: uv + pinned requirements (requirements.lock) + models. Needs internet once.
rem Stands on its own. Safe to run again: it only does what is missing.
setlocal
cd /d "%~dp0"
call :refresh_path

rem Test versions 0.1 and 0.2 linked these to the LIBERATOR folder next door.
rem rmdir without /s removes such a link (never what it points to) and leaves a real, filled folder alone.
rmdir ".venv" 2>nul
rmdir "models" 2>nul

where uv >nul 2>nul || (
  echo Installing uv package manager...
  winget install --id astral-sh.uv -e --accept-source-agreements --accept-package-agreements || goto fail
)
call :refresh_path
where ffmpeg >nul 2>nul || (
  echo Installing ffmpeg for MP3/M4A import...
  winget install --id Gyan.FFmpeg -e --accept-source-agreements --accept-package-agreements
)
if not exist ".venv\Scripts\python.exe" (
  uv venv .venv --python 3.12 || goto fail
)
uv pip install --python .venv\Scripts\python.exe -r requirements.lock --index-strategy unsafe-best-match --extra-index-url https://download.pytorch.org/whl/cu128 || goto fail

rem Reuse models from an older LIBERATOR next door. Hard links take no extra space and survive deleting the old folder.
if not exist "models" mkdir "models"
for /d %%d in ("..\*liberator*") do if /i not "%%~fd"=="%cd%" if exist "%%d\models\" (
  echo Reusing models from %%~fd
  for %%f in ("%%d\models\*") do if not exist "models\%%~nxf" (
    mklink /H "models\%%~nxf" "%%~ff" >nul 2>nul || copy "%%~ff" "models\" >nul
  )
)
".venv\Scripts\python.exe" -m liberator.fetch_models || goto fail
echo.
echo LIBERATOR+ is installed. Double-click LIBERATOR+.exe to start.
exit /b 0

:fail
echo.
echo The installation did not finish. Check your internet connection, then run install.bat again.
if not defined CI pause
exit /b 1

rem A window that is already open doesn't see programs installed since. Add the current PATH from the registry.
:refresh_path
set "PATH=%PATH%;%LOCALAPPDATA%\Microsoft\WinGet\Links;%ProgramFiles%\WinGet\Links"
for /f "tokens=2,*" %%a in ('reg query "HKCU\Environment" /v Path 2^>nul ^| findstr /i "REG_"') do call set "PATH=%%PATH%%;%%b"
exit /b 0
