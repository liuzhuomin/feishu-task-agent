@echo off
REM Windows 启动器
set ROOT=%~dp0..
python "%ROOT%\src\fta\cli.py" %*
