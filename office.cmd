@echo off
rem Double-click: open the back office with the latest data from GitHub,
rem press Enter in this window when done to save it to GitHub and close it.
rem From a terminal: office.cmd start ^| save ^| stop   (see office.ps1)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0office.ps1" %*
exit /b %errorlevel%
