@echo off
setlocal
if not exist "%~dp0start_transfer_ui.cmd" goto missing
call "%~dp0start_transfer_ui.cmd" %*
exit /b %errorlevel%
:missing
echo The UI launcher is missing. Keep all program files in the same folder.
pause
exit /b 1
