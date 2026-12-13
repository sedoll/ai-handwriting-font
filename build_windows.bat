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

python -m pip install --upgrade pip
pip install "torch>=2.8,<3" --index-url https://download.pytorch.org/whl/cpu || goto :fail
pip install -r requirements.txt "pyinstaller>=6.15,<7" || goto :fail

set "EXTRA_DATA="
if /i "%~1"=="--with-model" (
  python download_model.py || goto :fail
  set "EXTRA_DATA=--add-data korean-handwriting.pth;."
)

pyinstaller --noconfirm --clean --onedir --windowed --name "AI손글씨제작" ^
  --collect-all pypdfium2_raw --collect-data pypdfium2 ^
  --collect-submodules fontTools ^
  --add-data "dmfont;dmfont" ^
  --add-data "MODEL_SHA256.txt;." ^
  --add-data "LICENSE;." ^
  --add-data "THIRD_PARTY_LICENSES.md;." ^
  %EXTRA_DATA% app.py || goto :fail

if not exist "dist\AI손글씨제작\작성양식" mkdir "dist\AI손글씨제작\작성양식"
copy /y "AI손글씨제작_통합작성양식.pdf" "dist\AI손글씨제작\작성양식\" >nul
copy /y "AI손글씨제작_영문숫자_작성양식.pdf" "dist\AI손글씨제작\작성양식\" >nul
copy /y "AI손글씨제작_한글300자_작성양식.pdf" "dist\AI손글씨제작\작성양식\" >nul
copy /y "AI손글씨제작_기호40자_작성양식.pdf" "dist\AI손글씨제작\작성양식\" >nul
copy /y "LICENSE" "dist\AI손글씨제작\" >nul
copy /y "THIRD_PARTY_LICENSES.md" "dist\AI손글씨제작\" >nul

echo.
echo 완성: dist\AI손글씨제작\AI손글씨제작.exe
explorer "dist\AI손글씨제작"
pause
exit /b 0

:fail
echo 빌드에 실패했습니다.
pause
exit /b 1
