@echo off
setlocal
"%~dp0Service\Python\python.exe" -I -S -B -X utf8 "%~dp0Source\scripts\windows_app.py" %*
exit /b %errorlevel%
