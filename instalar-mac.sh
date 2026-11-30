#!/bin/bash
# Instala o SOMA Studios no Mac direto do GitHub (sem o aviso de segurança do Finder).
# Uso no Terminal:  bash <(curl -fsSL https://raw.githubusercontent.com/thiagorais/soma-studios/main/instalar-mac.sh)
set -e
TMP="$(mktemp -d)"
echo "  Baixando o SOMA Studios..."
curl -fsSL https://codeload.github.com/thiagorais/soma-studios/zip/refs/heads/main -o "$TMP/soma.zip"
unzip -q "$TMP/soma.zip" -d "$TMP"
bash "$TMP/soma-studios-main/INSTALAR-MAC.command"
