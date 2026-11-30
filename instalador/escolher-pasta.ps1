# Mostra os discos com espaço livre e deixa escolher onde instalar o SOMA Studios.
# Grava o caminho escolhido no arquivo passado em -Saida.
param([string]$Saida, [string]$Atual)
$ErrorActionPreference = 'Stop'
$padraoC = Join-Path $env:LOCALAPPDATA 'SOMAStudios'
$discos = Get-CimInstance Win32_LogicalDisk -Filter 'DriveType=3' | Sort-Object DeviceID
Write-Host ''
Write-Host '  Onde instalar o SOMA Studios? (precisa de uns 6 GB, mais o espaco das musicas)'
Write-Host ''
$opcoes = @()
$i = 1
if ($Atual -and (Test-Path $Atual)) {
  Write-Host ("   [Enter] Manter onde ja esta: {0}" -f $Atual)
}
foreach ($d in $discos) {
  $livre = [math]::Round($d.FreeSpace / 1GB, 1)
  $nome = if ($d.VolumeName) { $d.VolumeName } else { 'Disco local' }
  $destino = if ($d.DeviceID -eq $env:SystemDrive) { $padraoC } else { Join-Path ($d.DeviceID + '\') 'SOMA Studios' }
  $aviso = if ($livre -lt 6) { '  <- pouco espaco' } else { '' }
  Write-Host ("   [{0}] {1} {2}  -  {3} GB livres{4}" -f $i, $d.DeviceID, $nome, $livre, $aviso)
  $opcoes += $destino
  $i++
}
Write-Host ("   [P] Escolher outra pasta (abre a janela do Windows)")
Write-Host ''
while ($true) {
  $r = Read-Host '  Digite o numero e aperte Enter'
  if (-not $r -and $Atual) { $escolha = $Atual; break }
  if ($r -match '^[Pp]$') {
    Add-Type -AssemblyName System.Windows.Forms
    $dlg = New-Object System.Windows.Forms.FolderBrowserDialog
    $dlg.Description = 'Escolha a pasta onde o SOMA Studios vai ficar'
    $dlg.ShowNewFolderButton = $true
    if ($dlg.ShowDialog() -eq 'OK') { $escolha = Join-Path $dlg.SelectedPath 'SOMA Studios'; break }
    continue
  }
  if ($r -match '^\d+$' -and [int]$r -ge 1 -and [int]$r -le $opcoes.Count) { $escolha = $opcoes[[int]$r - 1]; break }
  Write-Host '  Opcao invalida, tente de novo.'
}
try { New-Item -ItemType Directory -Force -Path $escolha | Out-Null } catch {
  Write-Host "  Nao consegui criar a pasta $escolha : $($_.Exception.Message)"; exit 1
}
$livreGB = [math]::Round((Get-Item $escolha).PSDrive.Free / 1GB, 1)
if ($livreGB -lt 4) {
  Write-Host "  ATENCAO: so $livreGB GB livres nesse disco. Libere espaco ou escolha outro."
  exit 1
}
Set-Content -Path $Saida -Value $escolha -Encoding UTF8
Write-Host ''
Write-Host "  Instalando em: $escolha  ($livreGB GB livres)"
