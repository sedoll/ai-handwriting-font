@echo off
chcp 65001 > nul
setlocal
cd /d "%~dp0"

set "PYCMD="
where py >nul 2>nul && set "PYCMD=py -3"
if not defined PYCMD (
  where python >nul 2>nul && set "PYCMD=python"
)
if not defined PYCMD (
  echo Python 3.10 이상을 설치해 주세요.
  pause
  exit /b 1
)

if not exist .venv\Scripts\python.exe (
  %PYCMD% -m venv .venv || goto :fail
)
call .venv\Scripts\activate.bat

if not exist .venv\.installed_v2 (
  python -m pip install --upgrade pip
  where nvidia-smi >nul 2>nul && pip install "torch>=2.8,<3" --index-url https://download.pytorch.org/whl/cu128
  pip install -r requirements.txt || goto :fail
  echo ok> .venv\.installed_v2
)

python download_model.py || goto :fail
python app.py
exit /b 0

:fail
echo 설치에 실패했습니다. 인터넷 연결을 확인한 뒤 다시 실행해 주세요.
pause
exit /b 1
