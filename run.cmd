@echo off
setlocal
pushd "%~dp0" || exit /b 1
python -c "import sys; sys.exit(sys.version_info < (3,13))" >nul 2>&1
if errorlevel 1 (
    py -3 -B -X utf8 run.py %*
) else (
    python -B -X utf8 run.py %*
)
set "result=%errorlevel%"
popd
exit /b %result%
