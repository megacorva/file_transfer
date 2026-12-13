@echo off
setlocal
cd /d "%~dp0"
set "TRANSFER_PYTHON="
for /d %%D in ("%LocalAppData%\Programs\Python\Python*") do if exist "%%~fD\python.exe" set "TRANSFER_PYTHON=%%~fD\python.exe"
if not defined TRANSFER_PYTHON for /d %%D in ("%USERPROFILE%\AppData\Local\Programs\Python\Python*") do if exist "%%~fD\python.exe" set "TRANSFER_PYTHON=%%~fD\python.exe"
if defined TRANSFER_PYTHON goto run_local
py -3 -c "import sys, tkinter; sys.exit(sys.version_info < (3,10))" >nul 2>&1
if not errorlevel 1 goto run_py
python -c "import sys, tkinter; sys.exit(sys.version_info < (3,10))" >nul 2>&1
if not errorlevel 1 goto run_python
echo Python 3.10+ with Tkinter was not found.
pause
exit /b 1
:run_local
"%TRANSFER_PYTHON%" "%~dp0launch_transfer_ui.py" %*
goto done
:run_py
py -3 "%~dp0launch_transfer_ui.py" %*
goto done
:run_python
python "%~dp0launch_transfer_ui.py" %*
:done
if "%~1"=="--check" exit /b %errorlevel%
if not errorlevel 1 exit /b 0
echo Startup failed. See ui_startup_error.log in this folder.
pause
exit /b 1
