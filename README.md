# SOMA Studios

App de desktop (Windows e Mac) para separar faixas com IA, ler acordes, tom e BPM,
mudar tom e velocidade e importar músicas por link.

## Instalar

**Windows** — abra o PowerShell e cole:
```
irm https://raw.githubusercontent.com/thiagorais/soma-studios/main/instalar-windows.ps1 | iex
```

**Mac (chip Apple)** — abra o Terminal e cole:
```
bash <(curl -fsSL https://raw.githubusercontent.com/thiagorais/soma-studios/main/instalar-mac.sh)
```

Depois de instalado, o app avisa sozinho quando houver versão nova (botão **Atualizar agora**).

## Publicar uma atualização
1. Altere os arquivos e aumente o número em `app/VERSAO`.
2. `python3 publicar_atualizacao.py "o que mudou"` (gera o `manifest.json`).
3. Commit e push na branch `main`.
