@echo off
setlocal
cd /d "%~dp0"

set "PY_EXE="
set "PYW_EXE="

if exist "%~dp0.venv\Scripts\pythonw.exe" set "PYW_EXE=%~dp0.venv\Scripts\pythonw.exe"
if exist "%~dp0.venv\Scripts\python.exe" set "PY_EXE=%~dp0.venv\Scripts\python.exe"

if not defined PYW_EXE (
    for %%I in (pythonw.exe) do if not "%%~$PATH:I"=="" set "PYW_EXE=%%~$PATH:I"
)
if not defined PY_EXE (
    for %%I in (python.exe) do if not "%%~$PATH:I"=="" set "PY_EXE=%%~$PATH:I"
)

if not defined PYW_EXE if exist "%USERPROFILE%\miniconda3\pythonw.exe" set "PYW_EXE=%USERPROFILE%\miniconda3\pythonw.exe"
if not defined PY_EXE if exist "%USERPROFILE%\miniconda3\python.exe" set "PY_EXE=%USERPROFILE%\miniconda3\python.exe"

if not defined PYW_EXE if exist "%USERPROFILE%\anaconda3\pythonw.exe" set "PYW_EXE=%USERPROFILE%\anaconda3\pythonw.exe"
if not defined PY_EXE if exist "%USERPROFILE%\anaconda3\python.exe" set "PY_EXE=%USERPROFILE%\anaconda3\python.exe"

if "%~1"=="" (
    if defined PYW_EXE (
        start "" "%PYW_EXE%" "%~dp0main.py"
        exit /b 0
    )
    if defined PY_EXE (
        "%PY_EXE%" "%~dp0main.py"
        exit /b %ERRORLEVEL%
    )
) else (
    if defined PY_EXE (
        "%PY_EXE%" "%~dp0main.py" %*
        exit /b %ERRORLEVEL%
    )
)

echo [ERROR] Python executable not found. Please install Python or create .venv.
pause
exit /b 1
