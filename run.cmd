@echo off
setlocal
cd /d "%~dp0"
set "BUNDLED=C:\Users\Mechrevo\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"
if exist "%BUNDLED%" (
  set "PY=%BUNDLED%"
) else (
  set "PY=python"
)
echo Using: %PY%
"%PY%" run.py
endlocal
