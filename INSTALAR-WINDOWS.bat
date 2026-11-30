@echo off
chcp 65001 >nul
title Instalando o SOMA Studios
set "ORIG=%~dp0"
set "LEMBRETE=%LOCALAPPDATA%\SOMAStudios-local.txt"
set "ANTIGO=%LOCALAPPDATA%\EstudioStems"
echo.
echo   ==== Instalando o SOMA Studios ====
echo   Leva de 5 a 15 minutos na primeira vez. Deixe a janela aberta.

rem ---- onde estava instalado antes (para atualizar no mesmo lugar) ----
set "ATUAL="
if exist "%LEMBRETE%" set /p ATUAL=<"%LEMBRETE%"
if not defined ATUAL if exist "%LOCALAPPDATA%\SOMAStudios\app" set "ATUAL=%LOCALAPPDATA%\SOMAStudios"

rem ---- escolher o disco / pasta ----
set "ESCOLHA=%TEMP%\soma_destino.txt"
del "%ESCOLHA%" >nul 2>nul
powershell -NoProfile -ExecutionPolicy Bypass -File "%ORIG%instalador\escolher-pasta.ps1" -Saida "%ESCOLHA%" -Atual "%ATUAL%"
if errorlevel 1 goto erro
for /f "usebackq delims=" %%a in (`powershell -NoProfile -Command "(Get-Content -LiteralPath '%ESCOLHA%' -Encoding UTF8 -Raw).Trim()"`) do set "DEST=%%a"
if not defined DEST goto erro

rem tudo que é pesado (Python, cache de download, IA, músicas) fica no disco escolhido
set "UV_CACHE_DIR=%DEST%\.cache-uv"
set "UV_PYTHON_INSTALL_DIR=%DEST%\python"
rem internet instável / antivírus que inspeciona HTTPS: mais tentativas e certificados do Windows
set "UV_HTTP_RETRIES=10"
set "UV_HTTP_TIMEOUT=120"
set "UV_NATIVE_TLS=1"

echo.
echo   [1/5] Copiando o app...
robocopy "%ORIG%." "%DEST%" /E /XD .venv dados-janela biblioteca python .cache-uv instalador /XF *.command INSTALAR-WINDOWS.bat config.json /NFL /NDL /NJH /NJS /NP >nul

rem ---- traz músicas e modelos de uma instalação anterior em outro lugar ----
call :migrar "%ATUAL%"
call :migrar "%ANTIGO%"
cd /d "%DEST%"

where uv >nul 2>nul
if errorlevel 1 (
  echo   [2/5] Instalando o gerenciador uv...
  powershell -NoProfile -ExecutionPolicy ByPass -Command "irm https://astral.sh/uv/install.ps1 | iex" >nul
)
set "PATH=%USERPROFILE%\.local\bin;%PATH%"

echo   [3/5] Preparando o Python e a IA...
call :tentar uv venv -q --python 3.11 --allow-existing .venv
if errorlevel 1 goto erro
nvidia-smi >nul 2>nul
if errorlevel 1 (
  echo         Sem placa NVIDIA: versao para processador.
  call :tentar uv pip install -q --python .venv\Scripts\python.exe torch --index-url https://download.pytorch.org/whl/cpu
) else (
  echo         Placa NVIDIA encontrada: versao com GPU.
  call :tentar uv pip install -q --python .venv\Scripts\python.exe torch --index-url https://download.pytorch.org/whl/cu128
)
if errorlevel 1 goto erro
call :tentar uv pip install -q --python .venv\Scripts\python.exe -r requirements.txt
if errorlevel 1 goto erro
call :tentar uv pip install -q --no-deps --python .venv\Scripts\python.exe deeprhythm==0.0.13 nnaudio==0.3.3
if errorlevel 1 goto erro
rem libera os GB de cache de download que nao sao mais necessarios
uv cache clean >nul 2>nul
rmdir /s /q "%DEST%\.cache-uv" >nul 2>nul

echo   [4/5] Baixando os modelos de IA (cerca de 750 MB, so na primeira vez)...
call :tentar .venv\Scripts\python.exe app\baixar_modelos.py
if errorlevel 1 goto erro

echo   [5/5] Criando os atalhos...
.venv\Scripts\python.exe app\instalar_atalhos.py
> "%LEMBRETE%" echo %DEST%
del "%USERPROFILE%\Desktop\Estúdio Stems.lnk" >nul 2>nul
del "%APPDATA%\Microsoft\Windows\Start Menu\Programs\Estúdio Stems.lnk" >nul 2>nul

echo.
echo   Pronto! Instalado em %DEST%
echo   Abra pelo atalho "SOMA Studios" na Area de Trabalho ou no Menu Iniciar.
echo   Voce ja pode apagar a pasta do zip.
start "" "%DEST%\.venv\Scripts\pythonw.exe" "%DEST%\app\desktop.py"
timeout /t 5 >nul
exit /b 0

:migrar
set "VELHO=%~1"
if "%VELHO%"=="" exit /b 0
if /i "%VELHO%"=="%DEST%" exit /b 0
if not exist "%VELHO%" exit /b 0
if exist "%VELHO%\modelos" if not exist "%DEST%\modelos\htdemucs_6s.yaml" (
  echo         Trazendo os modelos de IA de %VELHO%...
  robocopy "%VELHO%\modelos" "%DEST%\modelos" /E /MOVE /NFL /NDL /NJH /NJS /NP >nul
)
if exist "%VELHO%\biblioteca" (
  echo         Trazendo suas musicas de %VELHO%...
  robocopy "%VELHO%\biblioteca" "%DEST%\biblioteca" /E /MOVE /NFL /NDL /NJH /NJS /NP >nul
)
if exist "%VELHO%\config.json" if not exist "%DEST%\config.json" copy /y "%VELHO%\config.json" "%DEST%\" >nul
if exist "%VELHO%\.venv" (
  echo         Removendo o Python da instalacao antiga para liberar espaco...
  rmdir /s /q "%VELHO%\.venv" >nul 2>nul
)
if exist "%VELHO%\python" rmdir /s /q "%VELHO%\python" >nul 2>nul
exit /b 0

:tentar
rem roda o comando; se falhar (ex.: internet caiu), espera e tenta de novo até 4 vezes
set /a "TENT=1"
:tentar_loop
%*
if not errorlevel 1 exit /b 0
if %TENT% GEQ 4 (
  echo.
  echo   A internet falhou 4 vezes seguidas nesta etapa. Confira a conexao e rode o instalador de novo:
  echo   ele continua de onde parou, sem baixar de novo o que ja baixou.
  exit /b 1
)
echo         A conexao falhou, tentando de novo ^(%TENT%/3^) em 10 segundos...
timeout /t 10 >nul
set /a "TENT+=1"
goto tentar_loop

:erro
echo.
echo   Algo deu errado na instalacao. Tire um print desta janela e mande para o Claude.
pause
exit /b 1
