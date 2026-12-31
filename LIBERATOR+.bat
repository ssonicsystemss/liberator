@echo off
rem LIBERATOR+ by sonicsystems - double-click to start. Opens in your browser; runs offline on this PC.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo LIBERATOR+ is not installed yet. Running the installer first...
  call "%~dp0install.bat" || exit /b 1
)
echo Starting LIBERATOR+... keep this window open while you use it. Close it to quit.
".venv\Scripts\python.exe" -m liberator.app
pause
