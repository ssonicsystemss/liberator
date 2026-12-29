@echo off
rem Reproducible install: uv + pinned requirements (requirements.lock). Needs internet once.
cd /d "%~dp0"
where uv >nul 2>nul || (
  echo Installing uv package manager...
  winget install --id astral-sh.uv -e --accept-source-agreements --accept-package-agreements || exit /b 1
)
where ffmpeg >nul 2>nul || (
  echo Installing ffmpeg for MP3/M4A import...
  winget install --id Gyan.FFmpeg -e --accept-source-agreements --accept-package-agreements
)
uv venv .venv --python 3.12 || exit /b 1
uv pip install --python .venv\Scripts\python.exe -r requirements.lock --index-strategy unsafe-best-match --extra-index-url https://download.pytorch.org/whl/cu128 || exit /b 1
".venv\Scripts\python.exe" -m liberator.fetch_models || exit /b 1
echo.
echo LIBERATOR is installed. Double-click LIBERATOR.exe to start.
