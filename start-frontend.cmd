@echo off
setlocal
cd /d "%~dp0frontend"
set "VITE_API_BASE_URL=http://127.0.0.1:8002"
set "VITE_API_PREFIX=/api"
set "VITE_LOCAL_V3_REVIEW=false"
if "%~1"=="--review-v3" set "VITE_LOCAL_V3_REVIEW=true"
echo Productization login: http://127.0.0.1:5174/login
echo API: %VITE_API_BASE_URL%%VITE_API_PREFIX%
call npm.cmd run dev -- --port 5174 --strictPort
exit /b %errorlevel%
