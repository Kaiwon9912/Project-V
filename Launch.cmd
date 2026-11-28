@echo off
setlocal
set "LINH_ROOT=%~dp0"
if exist "%LINH_ROOT%env\Scripts\pythonw.exe" (
    start "" "%LINH_ROOT%env\Scripts\pythonw.exe" "%LINH_ROOT%launch.py"
    exit /b 0
)
if exist "%LINH_ROOT%env\Scripts\python.exe" (
    "%LINH_ROOT%env\Scripts\python.exe" "%LINH_ROOT%launch.py"
    exit /b
)
echo Khong tim thay Python cua du an: %LINH_ROOT%env\Scripts\python.exe
echo Hay tao hoac khoi phuc moi truong env truoc khi mo Linh.
pause
exit /b 1
