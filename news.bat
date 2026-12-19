@echo off
rem News Provider in its own window. Uses the running digest server if there is one; otherwise starts one
rem and stops it when the window closes.
set ROOT=%~dp0
if exist "%ROOT%.venv\Scripts\pythonw.exe" (
  start "" "%ROOT%.venv\Scripts\pythonw.exe" "%ROOT%app\window.py" %*
) else (
  start "" pythonw "%ROOT%app\window.py" %*
)
