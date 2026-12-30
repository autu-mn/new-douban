@echo off
setlocal
pushd "%~dp0"
if errorlevel 1 exit /b 1
python -B -X utf8 demo\site_run.py
if errorlevel 1 pause
popd
endlocal
