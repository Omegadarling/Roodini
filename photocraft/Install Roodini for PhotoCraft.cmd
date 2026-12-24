@echo off
rem Opens Roodini's setup window for this Windows user. Roodini keeps a small Python of its own for that (python.org's,
rem with Pillow) in one folder: nothing is registered, no other program sees it, and no administrator is needed.
rem With an argument (--uninstall), or with a Python named in ROODINI_PYTHON, the installer runs in this window instead.
rem SPDX-License-Identifier: Apache-2.0
rem Delayed expansion stays off: it would take the exclamation marks out of folder names.
setlocal EnableExtensions DisableDelayedExpansion
rem cmd looks for a program in the current folder first. That can be Downloads, where a web page may have left a reg.bat.
set "NoDefaultCurrentDirectoryInExePath=1"
title Roodini
rem tools/make_photocraft_zip.py writes the release's version here.
set "VERSION="

set "SYS=%SystemRoot%\System32"
rem A 32-bit program that opens this file gets a 32-bit cmd, which finds Windows' own programs here.
if exist "%SystemRoot%\Sysnative\cmd.exe" set "SYS=%SystemRoot%\Sysnative"
if not defined LOCALAPPDATA set "LOCALAPPDATA=%USERPROFILE%\AppData\Local"
if not defined APPDATA set "APPDATA=%USERPROFILE%\AppData\Roaming"
set "BASE=%LOCALAPPDATA%\Roodini for PhotoCraft"
set "PROFILE=%APPDATA%\Roodini for PhotoCraft"
set "ASKED="

rem The program lies in files\ (the Windows download) or beside this file. Neither: see :from_zip.
set "HERE=%~dp0files\"
if not exist "%HERE%roodini_photocraft\install.py" set "HERE=%~dp0"
if not exist "%HERE%roodini_photocraft\install.py" set "HERE="

rem ROODINI_PYTHON, else the OPENFILL_PYTHON an older setup may still set, takes priority, even without Tk.
set "WANTVAR=ROODINI_PYTHON"
set "PY=%ROODINI_PYTHON%"
if not defined PY set "WANTVAR=OPENFILL_PYTHON"
if not defined PY set "PY=%OPENFILL_PYTHON%"
set "GIVEN="
if defined PY set "GIVEN=yes"
if defined HERE if defined GIVEN goto given

set "CONSOLE="
if not "%~1"=="" set "CONSOLE=yes"
if not defined CONSOLE echo Roodini is getting ready. A window opens in a few seconds.
set "ARCH=%PROCESSOR_ARCHITECTURE%"
if defined PROCESSOR_ARCHITEW6432 set "ARCH=%PROCESSOR_ARCHITEW6432%"
set "WHY=PhotoCraft and Roodini need a 64-bit Windows. This computer has a 32-bit one."
if /i "%ARCH%"=="x86" goto failed

rem One starter at a time: a second double-click waits here, then finds everything ready. Windows lets go of the file
rem when this program ends, however it ends. The setup window is opened after that, or it would hold the file too.
if not exist "%BASE%\" mkdir "%BASE%" 2>nul
set "LOCK=%BASE%\starter.lock"
set "WHY="
set /a TURN=0
:wait
set "MINE="
3>&2 2>nul (9>"%LOCK%" (set "MINE=yes" & call :prepare 2>&3))
if defined MINE goto prepared
set /a TURN+=1
if exist "%LOCK%" if %TURN% lss 900 ("%SYS%\ping.exe" -n 2 127.0.0.1 >nul & goto wait)
call :prepare
:prepared
del /q "%LOCK%" 2>nul
if defined HERE goto found
rmdir "%BASE%" 2>nul
set "WHY=Please unzip the whole folder first: right-click the zip file, Extract All. Then open this file there again."
goto failed

:found
if defined GIVEN goto given
if defined PY goto ready
if not defined SEARCH goto failed
rem The way out: a Python that is on this computer already.
call :search
if not defined PY goto failed
:ready
if defined CONSOLE goto console
if defined BROWSER goto console
rem A program without a window would say nothing about a file that is gone.
set "WHY=A part of Roodini is damaged. Please download Roodini again and open the new file."
if not exist "%HERE%Roodini setup.pyw" goto failed
for %%P in ("%PY%") do set "WINDOW=%%~dpPpythonw.exe"
if not exist "%WINDOW%" set "WINDOW=%PY%"
start "" /d "%SystemRoot%" "%WINDOW%" "%HERE%Roodini setup.pyw" && exit /b 0
set "WHY=Windows did not let Roodini start. On a company computer, ask the person who looks after it."

:failed
echo.
echo %WHY%
echo.
echo Press any key to close this window.
pause >nul
exit /b 1

:given
"%PY%" -c "import sys, PIL; sys.exit(sys.version_info < (3, 10))" >nul 2>&1 && goto console
set "WHY=%WANTVAR% must point to Python 3.10 or newer with Pillow."
goto failed

:console
for %%P in ("%PY%") do echo Using Python: %%~P
set "ROODINI_FOLDER=%HERE%."
set "RUN=import os, sys; sys.path.insert(0, os.environ['ROODINI_FOLDER']); from roodini_photocraft.install import main"
"%PY%" -c "%RUN%; raise SystemExit(main(sys.argv[1:]))" %*
set "RESULT=%ERRORLEVEL%"
pause
exit /b %RESULT%

rem --- everything that two starters must not do at the same time ------------------------------------------------------
:prepare
if not defined HERE call :from_zip
if not defined HERE exit /b
if not defined PY call :runtime
exit /b

rem Opened inside the zip, Windows unpacks this one file alone. The zip it came from lists a file with this version in
rem its name; it is unpacked beside Roodini's own folders, and the setup removes that again when it is done.
:from_zip
if not defined VERSION exit /b
if not exist "%SYS%\tar.exe" exit /b
set "ZIP="
set "DOWN="
for /f "tokens=2,*" %%A in ('reg query "HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders" /v "{374DE290-123F-4565-9164-39C4925E467B}" 2^>nul') do (
  if "%%A"=="REG_EXPAND_SZ" call set "DOWN=%%B"
  if "%%A"=="REG_SZ" set "DOWN=%%B"
)
for %%D in ("%DOWN%" "%USERPROFILE%\Downloads" "%USERPROFILE%\Desktop" "%OneDrive%\Desktop" "%USERPROFILE%\Documents") do (
  if not defined ZIP set "IN=%%~D" & call :look_in
)
if not defined ZIP exit /b
set "OUT=%BASE%\setup"
for %%F in ("%ZIP%") do set "MADE=%VERSION%, %%~zF, %%~tF"
set "HAVE="
if exist "%OUT%\from.txt" set /p HAVE=<"%OUT%\from.txt"
if "%HAVE%"=="%MADE%" set "HERE=%OUT%\files\" & exit /b
if exist "%OUT%.new" rmdir /s /q "%OUT%.new" 2>nul
mkdir "%OUT%.new" 2>nul
set "FILE=%ZIP%"
set "TO=%OUT%.new"
set "HOW=--strip-components 1"
call :unpack || exit /b
if not exist "%OUT%.new\files\roodini_photocraft\install.py" exit /b
>"%OUT%.new\from.txt" echo %MADE%
if exist "%OUT%" rmdir /s /q "%OUT%" 2>nul
if not exist "%OUT%" ren "%OUT%.new" "setup" 2>nul
set "HERE=%OUT%\files\"
if exist "%OUT%.new\from.txt" set "HERE=%OUT%.new\files\"
exit /b

:look_in
if not defined IN exit /b
for /f "delims=" %%Z in ('dir /b /a-d /o-d "%IN%\Roodini-for-PhotoCraft-Windows*.zip" 2^>nul') do (
  if not defined ZIP set "ONE=%IN%\%%Z" & call :ours
)
exit /b

:ours
set "NAME=Roodini for PhotoCraft/files/version-%VERSION%.txt"
"%SYS%\tar.exe" -tf - <"%ONE%" 2>nul | "%SYS%\findstr.exe" /x /c:"%NAME%" >nul && set "ZIP=%ONE%"
if not defined ZIP ("%SYS%\tar.exe" -tf "%ONE%" 2>nul | "%SYS%\findstr.exe" /x /c:"%NAME%" >nul && set "ZIP=%ONE%")
exit /b

rem Unpacks FILE into the folder TO; HOW has more words for tar.exe. That one cannot follow a name with letters that this
rem Windows has no code page for, as a user may have, so it works in the folder itself and reads the file from its input.
:unpack
pushd "%TO%" || exit /b 1
"%SYS%\tar.exe" -xf - %HOW% <"%FILE%" 2>nul
set "ENDED=%ERRORLEVEL%"
popd
if "%ENDED%"=="0" exit /b 0
"%SYS%\tar.exe" -xf "%FILE%" -C "%TO%" %HOW% 2>nul
exit /b %ERRORLEVEL%

rem --- Roodini's own Python -------------------------------------------------------------------------------------------
rem PY becomes its python.exe. Else WHY says what is wrong, and SEARCH whether another Python on this computer may help.
rem tests/check_pins.py and photocraft/pins.json hold the same names, addresses and SHA-256.
:pins_amd64
set "PY_NAME=python-3.13.17-amd64.zip"
set "PY_URL=https://www.python.org/ftp/python/3.13.17/python-3.13.17-amd64.zip"
set "PY_SHA=b26ca4b4ee51e157836049934d2b8eabd55939be296f3130254251b6df96ec2f"
set "PIL_NAME=pillow-13.0.0-cp313-cp313-win_amd64.whl"
set "PIL_URL=https://files.pythonhosted.org/packages/d7/ed/1b16fb66a37e1b9e41370b93b2c614c7da761a5b2a41dc333f7af4639962/pillow-13.0.0-cp313-cp313-win_amd64.whl"
set "PIL_SHA=9dda0788a9932776a75d8bcc020076edc308ce2508b51f6739a45e3158b3fc42"
exit /b
:pins_arm64
set "PY_NAME=python-3.13.17-arm64.zip"
set "PY_URL=https://www.python.org/ftp/python/3.13.17/python-3.13.17-arm64.zip"
set "PY_SHA=43b2c7f1c74bdbe4523e93ff9107d5a4506fb89c9440407323ba39e437ae459f"
set "PIL_NAME=pillow-13.0.0-cp313-cp313-win_arm64.whl"
set "PIL_URL=https://files.pythonhosted.org/packages/87/7d/8d02eba9f7ecc87f8e90f731e032cc4773802f2a843763afd0c66a535ff4/pillow-13.0.0-cp313-cp313-win_arm64.whl"
set "PIL_SHA=40a266371ece581e5de13b6635ef78d7487824af80561b6ca27694a88c19bc0f"
exit /b

:runtime
set "RUNTIME=%BASE%\runtime"
set "STAGE=%BASE%\runtime.new"
set "OLD=%BASE%\runtime.old"
set "CACHE=%BASE%\downloads"
set "PTH=python313._pth"
set "MARK=roodini-runtime-3.13.17-13.0.0.txt"
rem Its own files only, Tk works, and Pillow is there. Whether Windows lets Pillow run is found out by the window, which
rem can explain it.
set "TEST=import sys, os, ssl, ctypes, tkinter, PIL; tkinter.Tcl()"
set "TEST=%TEST%; sys.exit(not sys.flags.isolated or not any(n.startswith('_imaging.') for n in os.listdir(PIL.__path__[0])))"
set "SEARCH="
if exist "%RUNTIME%\%MARK%" "%RUNTIME%\python.exe" -c "%TEST%" >nul 2>&1 && goto have
rem An older download is opened beside a newer Roodini: that one keeps its Python, which does for this window as well.
set "NEWER=import os, re, sys; v = lambda t: [int(n) for n in re.findall('[0-9]+', t)[:3]]"
set "NEWER=%NEWER%; here = open(os.path.join(os.environ['BASE'], 'app', 'roodini_photocraft', '__init__.py'), encoding='utf-8').read()"
set "NEWER=%NEWER%; sys.exit(v(re.search('__version__ = .([0-9.]+)', here)[1]) <= v(os.environ['VERSION']))"
if defined VERSION if exist "%RUNTIME%\python.exe" "%RUNTIME%\python.exe" -c "%NEWER%" >nul 2>&1 && "%RUNTIME%\python.exe" -c "%TEST%" >nul 2>&1 && goto have
set "SEARCH=yes"
set "WHY=Roodini needs Windows 10 version 1803 or newer. Please install the Windows updates first."
if not exist "%SYS%\tar.exe" exit /b
rem Windows 11 on an ARM processor runs the x64 files that come with the download; what it does not run, it gets as ARM64.
set "KIND=amd64"
if /i "%ARCH%"=="ARM64" if not exist "%HERE%runtime\python-3.13.17-amd64.zip" set "KIND=arm64"
call :make && goto have
if /i "%ARCH%"=="ARM64" if "%KIND%"=="amd64" set "KIND=arm64" & call :make && goto have
if exist "%STAGE%" rmdir /s /q "%STAGE%" 2>nul
exit /b
:have
set "PY=%RUNTIME%\python.exe"
rem Only what is known to be its own: a half loaded PhotoCraft may lie there too.
for %%K in (amd64 arm64) do call :pins_%%K & call :tidy
rmdir "%CACHE%" 2>nul
exit /b

:tidy
for %%F in ("%PY_NAME%" "%PIL_NAME%") do del /q "%CACHE%\%%~F" "%CACHE%\%%~F.part" 2>nul
exit /b

rem Makes the runtime for KIND from its two files. Errorlevel 0 when it is in its place, or the old one still works.
:make
call :pins_%KIND%
set "NAME=%PY_NAME%"
set "URL=%PY_URL%"
set "WANT=%PY_SHA%"
call :fetch || exit /b 1
set "PY_FILE=%FILE%"
set "NAME=%PIL_NAME%"
set "URL=%PIL_URL%"
set "WANT=%PIL_SHA%"
call :fetch || exit /b 1
set "PIL_FILE=%FILE%"

set "WHY=Roodini could not write its files. Please check that drive %BASE:~0,1% has 1 GB of free room, then open this file again."
if exist "%STAGE%" rmdir /s /q "%STAGE%" 2>nul
mkdir "%STAGE%" 2>nul
if not exist "%STAGE%" exit /b 1
set "FILE=%PY_FILE%"
set "TO=%STAGE%"
set "HOW=--exclude Doc --exclude include --exclude libs --exclude Lib/idlelib --exclude Lib/ensurepip --exclude Lib/turtledemo --exclude Lib/site-packages/pip* --exclude tcl/nmake"
call :unpack || exit /b 1
if not exist "%STAGE%\Lib\site-packages" mkdir "%STAGE%\Lib\site-packages"
set "FILE=%PIL_FILE%"
set "TO=%STAGE%\Lib\site-packages"
set "HOW="
call :unpack || exit /b 1
rem With this file it reads only its own folder, never PYTHONPATH, PYTHONHOME, the registry or packages of pip --user.
>"%STAGE%\%PTH%" (echo DLLs& echo Lib& echo .& echo Lib\site-packages)
set "WHY=Windows did not let Roodini start. On a company computer, ask the person who looks after it."
"%STAGE%\python.exe" -c "%TEST%" >nul 2>"%BASE%\runtime-error.txt" || exit /b 1
del /q "%BASE%\runtime-error.txt" 2>nul
>"%STAGE%\%MARK%" echo Python 3.13.17 from python.org and Pillow 13.0.0 from pypi.org, only for Roodini.

rem The new folder takes the place of the old one, so icons and taskbar pins keep working. The one that loads the AI in
rem the background runs from it: this file tells it to put its task back and end. With PhotoCraft open it is left alone.
if exist "%OLD%" rmdir /s /q "%OLD%" 2>nul
set /a TRY=3
set "QUIT="
if exist "%RUNTIME%\pythonw.exe" if not exist "%PROFILE%\companion.json" if exist "%PROFILE%\roodini\tasks\" set "QUIT=%PROFILE%\roodini\tasks\quit"
if defined QUIT set /a TRY=20
rem Nobody runs from a folder that is not there yet. Then only a virus scanner is in the way, which looks at the new files.
if not exist "%RUNTIME%" set /a TRY=60
if defined QUIT >"%QUIT%" echo an update of Roodini's Python
:swap
rem Windows would rename the folder under a running Roodini, which would then mix two Pythons. A running program cannot
rem be opened for writing, so that tells whether it runs (nothing is written).
if exist "%RUNTIME%\pythonw.exe" 2>nul (>>"%RUNTIME%\pythonw.exe" call ) || goto busy
if exist "%RUNTIME%" ren "%RUNTIME%" "runtime.old" 2>nul
if not exist "%RUNTIME%" ren "%STAGE%" "runtime" 2>nul
if exist "%RUNTIME%\%MARK%" goto swapped
if not exist "%RUNTIME%" if exist "%OLD%" ren "%OLD%" "runtime" 2>nul
:busy
set /a TRY-=1
if %TRY% gtr 0 ("%SYS%\ping.exe" -n 2 127.0.0.1 >nul & goto swap)
if defined QUIT del /q "%QUIT%" 2>nul
if exist "%STAGE%" rmdir /s /q "%STAGE%" 2>nul
rem In use. The old one does as well: it is replaced the next time this file is opened.
"%RUNTIME%\python.exe" -c "%TEST%" >nul 2>&1 && exit /b 0
set "WHY=Another program is holding Roodini's new files, most likely your virus scanner. Please open this file again in a few minutes."
if not exist "%RUNTIME%\pythonw.exe" exit /b 1
set "SEARCH="
set "WHY=Roodini is open. Please close PhotoCraft first, then open this file again."
exit /b 1
:swapped
if defined QUIT del /q "%QUIT%" 2>nul
if exist "%OLD%" rmdir /s /q "%OLD%" 2>nul
exit /b 0

rem FILE becomes the file NAME: from the download, from the last try, from its publisher or from Roodini's own release.
rem Its SHA-256 must be WANT.
:fetch
set "WHY="
set "FILE=%HERE%runtime\%NAME%"
if exist "%FILE%" call :check && exit /b 0
if exist "%FILE%" set "WHY=A part of Roodini is damaged. Please download Roodini again and open the new file."
if not defined WHY set "WHY=Roodini could not reach the internet. Please check the connection and open this file again."
set "FILE=%CACHE%\%NAME%"
if exist "%FILE%" call :check && exit /b 0
if exist "%FILE%" del /q "%FILE%"
if not defined ASKED (
  echo.
  echo Roodini needs a small Python of its own: 40 MB from python.org and pypi.org. Nothing else on this computer changes.
  echo Press any key to get it. To stop here, close this window.
  pause >nul
)
set "ASKED=yes"
if not exist "%CACHE%" mkdir "%CACHE%" 2>nul
set "DEST=%FILE%"
set "FILE=%DEST%.part"
echo Getting %NAME% ...
call :load && goto arrived
if not defined VERSION exit /b 1
set "URL=https://github.com/Omegadarling/Roodini/releases/download/photocraft-v%VERSION%/%NAME%"
call :load || exit /b 1
:arrived
move /y "%FILE%" "%DEST%" >nul
set "FILE=%DEST%"
exit /b 0

rem FILE from URL. curl.exe goes on where a broken download ended; whatever it says, the checksum decides.
:load
set /a TURN=0
if not exist "%SYS%\curl.exe" goto by_powershell
:again
"%SYS%\curl.exe" --fail --location --proto "=https" --retry 2 --connect-timeout 20 --speed-limit 500 --speed-time 60 --continue-at - --progress-bar --output "%FILE%" "%URL%"
set "ENDED=%ERRORLEVEL%"
if exist "%FILE%" call :check && exit /b 0
if "%ENDED%"=="0" goto differs
rem 6 and 7: no such name, no answer. Another try right away would say the same.
if "%ENDED%"=="6" goto by_powershell
if "%ENDED%"=="7" goto by_powershell
set /a TURN+=1
if %TURN% lss 4 ("%SYS%\ping.exe" -n 3 127.0.0.1 >nul & goto again)
:by_powershell
rem A company's proxy, which only the settings of Windows know, or a Windows without curl.exe.
"%SYS%\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -Command "$ProgressPreference='SilentlyContinue'; try{[Net.ServicePointManager]::SecurityProtocol=[Net.ServicePointManager]::SecurityProtocol -bor 3072}catch{}; try{[Net.WebRequest]::DefaultWebProxy.Credentials=[Net.CredentialCache]::DefaultCredentials}catch{}; try{Invoke-WebRequest -UseBasicParsing -Uri $env:URL -OutFile $env:FILE -ErrorAction Stop; exit 0}catch{Write-Host $_.Exception.Message; exit 1}"
if errorlevel 1 exit /b 1
if exist "%FILE%" call :check && exit /b 0
:differs
if exist "%FILE%" del /q "%FILE%"
exit /b 1

rem Errorlevel 0 when the SHA-256 of FILE is WANT.
:check
set "HASH="
for /f "skip=1 tokens=* delims=" %%H in ('%SYS%\certutil.exe -hashfile "%FILE%" SHA256 2^>nul') do if not defined HASH set "HASH=%%H"
if defined HASH set "HASH=%HASH: =%"
if /i "%HASH%"=="%WANT%" exit /b 0
set "HASH="
for /f "tokens=* delims=" %%H in ('%SYS%\WindowsPowerShell\v1.0\powershell.exe -NoProfile -NonInteractive -Command "(Get-FileHash -Algorithm SHA256 -LiteralPath $env:FILE).Hash" 2^>nul') do set "HASH=%%H"
if /i "%HASH%"=="%WANT%" exit /b 0
exit /b 1

rem --- a Python that is on this computer ------------------------------------------------------------------------------
rem PY becomes the best one there is. The window needs Tk. A Python with Tk that already has Pillow comes first, then the
rem newest one with Tk, which gets Pillow for this user; where that does not work, the next one.
:search
echo Looking for another Python on this computer ...
rem An import that fails ends quietly: Python 3.15 would look through the whole current folder for a similar name.
set "TRY=import sys; sys.excepthook = lambda *error: None; import"
set FAILED=
set "BROWSER="
set "NEED=tkinter, PIL.Image"
call :newest
if defined PY exit /b
rem Not to a Python whose packages something else looks after (uv, MSYS2: PEP 668), nor to a virtual environment.
set "NEED=os, pip, sysconfig, tkinter"
set "NEED=%NEED%; managed = os.path.exists(os.path.join(sysconfig.get_path('stdlib'), 'EXTERNALLY-MANAGED'))"
set "NEED=%NEED%; (managed or sys.prefix != sys.base_prefix) and sys.exit()"
:add
call :newest
if not defined PY goto no_tk
for %%P in ("%PY%") do echo Adding Pillow, which opens pictures, to %%~P ...
"%PY%" -m pip install --user --quiet --disable-pip-version-check --only-binary :all: pillow
"%PY%" -c "%TRY% tkinter, PIL.Image" >nul 2>&1 && exit /b
set FAILED=%FAILED% "%PY%"
goto add

:no_tk
rem Without Tk the Roodini panel opens as a tab in the user's default browser instead: ComfyUI's own Python works.
rem The engine Roodini manages is under Roodini\ComfyUI; one OpenFill set up earlier stays under OpenFill\ComfyUI.
set "NEED=PIL"
set SEEN=
for %%D in (
  "%LOCALAPPDATA%\Roodini\ComfyUI" "%LOCALAPPDATA%\OpenFill\ComfyUI" "C:\AI\ComfyUI" "C:"
  "%USERPROFILE%" "%USERPROFILE%\Downloads" "%USERPROFILE%\Desktop"
) do if not defined PY set "ONE=%%~D\ComfyUI_windows_portable\python_embeded\python.exe" & call :look
if not defined PY exit /b
set "BROWSER=yes"
echo Roodini opens in your browser, with ComfyUI's own Python.
exit /b

rem PY becomes the newest Python 3.10 or later that can import NEED, if there is one. Looked at are the folders of
rem python.org's installer (for one user, for all users) and of its install manager, the registry (PEP 514), the list
rem of the py launcher and the PATH. The one from the Microsoft Store comes last, whoever lists it: it keeps what it
rem writes to AppData in a private folder.
:newest
set "PY="
set "BEST=300009"
set "STORE="
set SEEN=%FAILED%
for /d %%D in (
  "%LOCALAPPDATA%\Programs\Python\Python3*" "%ProgramFiles%\Python3*" "%ProgramFiles(x86)%\Python3*"
  "%LOCALAPPDATA%\Python\pythoncore-3*"
) do set "ONE=%%~D\python.exe" & call :look
rem What the next three say may be words instead of a path ("No installed Pythons found"): only a file is looked at.
for %%K in (HKCU\Software\Python HKLM\Software\Python HKLM\Software\Wow6432Node\Python) do (
  for /f "tokens=2,*" %%A in ('reg query %%K /s /v ExecutablePath 2^>nul') do (
    if "%%A"=="REG_SZ" if exist "%%~B" set "ONE=%%~B" & call :look
  )
)
for /f "tokens=1,*" %%A in ('py -0p 2^>nul ^<nul') do for /f "tokens=* delims=* " %%P in ("%%~B") do (
  if exist "%%~P" set "ONE=%%~P" & call :look
)
for /f "delims=" %%P in ('where python.exe 2^>nul') do if exist "%%~P" set "ONE=%%~P" & call :look
set "ONE=%USERPROFILE%\Documents\ComfyUI\.venv\Scripts\python.exe"
call :look
if defined PY exit /b
set "STORE=yes"
for /d %%D in (
  "%LOCALAPPDATA%\Microsoft\WindowsApps\PythonSoftwareFoundation.Python.3*"
) do set "ONE=%%~D\python.exe" & call :look
exit /b

rem Looks at the Python ONE. Its exit code is its version (3.14: 300014) when it can import NEED, else a smaller number;
rem 50000 more with a Tk below 9: Roodini was not tried on Tk 9 on Windows.
rem ONE is not handed over with the call, which would take a percent sign out of a folder name and double a caret.
rem Nothing in WindowsApps is started before the Store's turn: the python.exe there may only open the Store.
:look
if not exist "%ONE%" exit /b
if not defined STORE if not "%ONE:\Microsoft\WindowsApps\=%"=="%ONE%" exit /b
for %%S in (%SEEN%) do if /i "%%~S"=="%ONE%" exit /b
set SEEN=%SEEN% "%ONE%"
set "SAYS=50000 * (getattr(sys.modules.get('tkinter'), 'TkVersion', 9) < 9)"
"%ONE%" -c "%TRY% %NEED%; sys.exit(100000 * sys.version_info[0] + sys.version_info[1] + %SAYS%)" <nul >nul 2>&1
if %ERRORLEVEL% gtr %BEST% (
  set "BEST=%ERRORLEVEL%"
  set "PY=%ONE%"
)
exit /b
