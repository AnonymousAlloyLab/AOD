@echo off
setlocal DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
set "JAVA_HOME=%CD%\runtime\java"
set "PATH=%JAVA_HOME%\bin;%PATH%"
if not exist "runtime\python\python.exe" goto missing
if not exist "%JAVA_HOME%\bin\java.exe" goto missing
"runtime\python\python.exe" -E -s -B -X utf8 run.py %*
set "result=%errorlevel%"
popd
exit /b %result%
:missing
echo Missing bundled Python or Java. Extract the entire AOD archive again. 1>&2
popd
exit /b 1
