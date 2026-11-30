# Instala o SOMA Studios no Windows direto do GitHub.
# Uso no PowerShell:  irm https://raw.githubusercontent.com/thiagorais/soma-studios/main/instalar-windows.ps1 | iex
$ErrorActionPreference = 'Stop'
$tmp = Join-Path $env:TEMP ("soma-" + [guid]::NewGuid().ToString('N').Substring(0,8))
New-Item -ItemType Directory -Path $tmp | Out-Null
Write-Host '  Baixando o SOMA Studios...'
Invoke-WebRequest -UseBasicParsing 'https://codeload.github.com/thiagorais/soma-studios/zip/refs/heads/main' -OutFile "$tmp\soma.zip"
Expand-Archive "$tmp\soma.zip" -DestinationPath $tmp
& cmd /c "`"$tmp\soma-studios-main\INSTALAR-WINDOWS.bat`""
