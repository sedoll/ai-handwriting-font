@echo off
chcp 65001 > nul
setlocal
cd /d "%~dp0"
where py >nul 2>nul || (echo Python 3.11 이상을 설치해 주세요. & pause & exit /b 1)
if not exist .venv\Scripts\python.exe (
  py -m venv .venv
  call .venv\Scripts\activate.bat
  python -m pip install --upgrade pip
  pip install -r requirements.txt || goto :fail
) else (
  call .venv\Scripts\activate.bat
)
python app.py
exit /b 0
:fail
echo 설치에 실패했습니다.
pause
exit /b 1
