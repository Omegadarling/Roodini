@echo off
rem The installer of Roodini for GIMP 3 (built on OpenFill): double-click this file. It runs install.ps1 and waits for a key at the end.
rem Not for PhotoCraft: that one is "Install Roodini for PhotoCraft", in the download for Windows.
rem SPDX-License-Identifier: Apache-2.0
setlocal
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1" %*
set RESULT=%ERRORLEVEL%
echo.
if not "%RESULT%"=="0" echo The installer stopped with an error (see the message above).
pause
exit /b %RESULT%
