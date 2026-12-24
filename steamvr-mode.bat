@echo off
rem SteamVR without a headset, or back to normal. Usage: steamvr-mode.bat no_hmd ^| normal ^| status
rem Close SteamVR first. See m2m\utils\steamvr.py.
cd /d "%~dp0" || exit /b 1
.venv\Scripts\python.exe -m m2m.utils.steamvr %*
exit /b %ERRORLEVEL%
