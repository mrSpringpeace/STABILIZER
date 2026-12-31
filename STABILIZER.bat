@echo off
rem Starts STABILIZER without a console window. Uses the project's virtual
rem environment (.venv or venv) when there is one, otherwise the system Python.
set "PYDIR="
if exist "%~dp0venv\Scripts\pythonw.exe" set "PYDIR=%~dp0venv\Scripts\"
if exist "%~dp0.venv\Scripts\pythonw.exe" set "PYDIR=%~dp0.venv\Scripts\"
"%PYDIR%python" -c "import sys, importlib.util as u; sys.exit(any(u.find_spec(m) is None for m in ('PySide6', 'numpy', 'scipy', 'docx')))" >nul 2>nul
if errorlevel 1 goto missing
start "" "%PYDIR%pythonw" "%~dp0main.py" %*
exit /b 0

:missing
echo STABILIZER cannot start: Python or its libraries were not found.
echo.
echo Run these two commands in %~dp0 and start STABILIZER.bat again:
echo   py -3 -m venv .venv
echo   .venv\Scripts\python -m pip install -r requirements.txt
echo.
pause
exit /b 1
