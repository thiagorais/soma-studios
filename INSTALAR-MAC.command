#!/bin/bash
# Instalador do SOMA Studios para Mac (chip Apple).
# Rode pelo Terminal:  bash  (arraste este arquivo)  Enter
ORIG="$(cd "$(dirname "$0")" && pwd)"
INTERNO="$HOME/Library/Application Support/SOMA Studios"
LEMBRETE="$HOME/Library/Application Support/SOMA Studios-local.txt"
ANTIGO="$HOME/Library/Application Support/Estudio Stems"
clear
echo ""
echo "  ==== Instalando o SOMA Studios ===="
echo "  Leva de 5 a 15 minutos na primeira vez. Deixe esta janela aberta."
if [ "$(uname -m)" != "arm64" ]; then
  echo "  Este Mac é Intel. O app precisa de um Mac com chip Apple (M1 ou mais novo)."
  read -p "  Enter para sair"; exit 1
fi
pkill -f "app/desktop.py" 2>/dev/null

livre_gb() { df -k "$1" 2>/dev/null | awk 'NR==2{printf "%.1f", $4/1048576}'; }
tipo_fs() { diskutil info "$1" 2>/dev/null | awk -F: '/Type \(Bundle\)/{gsub(/ /,"",$2); print $2}'; }

# ---- onde instalar ----
ATUAL=""
[ -f "$LEMBRETE" ] && ATUAL="$(cat "$LEMBRETE")"
[ -z "$ATUAL" ] && [ -d "$INTERNO/app" ] && ATUAL="$INTERNO"
VOLS=()
while IFS= read -r v; do
  [ -w "$v" ] || continue
  VOLS+=("$v")
done < <(find /Volumes -maxdepth 1 -mindepth 1 -type d 2>/dev/null)

DEST="$INTERNO"; EXTRA=""   # EXTRA = disco externo usado só para músicas, modelos e temporários
echo ""
echo "  Onde instalar? (precisa de ~6 GB livres durante a instalação; depois ~3 GB + músicas)"
[ -n "$ATUAL" ] && echo "   [Enter] Manter onde já está: $ATUAL"
echo "   [0] Neste Mac  ($(livre_gb "$HOME") GB livres)"
i=1
for v in "${VOLS[@]}"; do
  echo "   [$i] $(basename "$v")  ($(livre_gb "$v") GB livres, formato $(tipo_fs "$v"))"
  i=$((i+1))
done
while true; do
  read -p "  Digite o número e aperte Enter: " R
  if [ -z "$R" ] && [ -n "$ATUAL" ]; then DEST="$ATUAL"; break; fi
  if [ "$R" = "0" ] || { [ -z "$R" ] && [ ${#VOLS[@]} -eq 0 ]; }; then DEST="$INTERNO"; break; fi
  if [[ "$R" =~ ^[0-9]+$ ]] && [ "$R" -ge 1 ] && [ "$R" -le ${#VOLS[@]} ]; then
    V="${VOLS[$((R-1))]}"
    case "$(tipo_fs "$V")" in
      apfs|hfs) DEST="$V/SOMA Studios" ;;   # formato do Mac: o app inteiro vai para lá
      *) DEST="$INTERNO"; EXTRA="$V/SOMA Studios"
         echo "  Esse disco está em formato de Windows/universal ($(tipo_fs "$V"))."
         echo "  O programa fica neste Mac (~3 GB) e as músicas, os modelos de IA e os"
         echo "  arquivos temporários da instalação vão para $(basename "$V")." ;;
    esac
    break
  fi
  echo "  Opção inválida."
done
mkdir -p "$DEST" || { echo "  Não consegui criar $DEST"; exit 1; }
[ -n "$EXTRA" ] && { mkdir -p "$EXTRA" || { echo "  Não consegui escrever em $EXTRA"; exit 1; }; }

# arquivos temporários do download (os maiores) no disco com mais espaço
TMPDISCO="${EXTRA:-$DEST}"
export UV_CACHE_DIR="$TMPDISCO/.cache-instalacao"

# ---- traz instalações anteriores ----
for VELHO in "$ATUAL" "$INTERNO" "$ANTIGO"; do
  [ -z "$VELHO" ] || [ "$VELHO" = "$DEST" ] || [ ! -d "$VELHO" ] && continue
  if [ -d "$VELHO/modelos" ] && [ ! -d "$DEST/modelos" ] && [ -z "$EXTRA" ]; then mv "$VELHO/modelos" "$DEST/" 2>/dev/null; fi
  if [ -d "$VELHO/biblioteca" ] && [ ! -d "$DEST/biblioteca" ] && [ -z "$EXTRA" ]; then echo "  Trazendo suas músicas..."; mv "$VELHO/biblioteca" "$DEST/" 2>/dev/null; fi
  [ -f "$VELHO/config.json" ] && [ ! -f "$DEST/config.json" ] && cp "$VELHO/config.json" "$DEST/"
  rm -rf "$VELHO/.venv" "$VELHO/.cache-instalacao" 2>/dev/null
done
rm -rf "$HOME/.cache/uv" 2>/dev/null   # sobra da tentativa anterior

echo ""
echo "  [1/5] Copiando o app para $DEST ..."
rsync -a --exclude ".venv" --exclude "dados-janela" --exclude "biblioteca" --exclude "config.json" \
  --exclude "*.command" --exclude "instalador" --exclude "*.bat" "$ORIG/" "$DEST/"
cd "$DEST" || exit 1

if [ -n "$EXTRA" ]; then
  # músicas e modelos no disco externo
  [ -d "$DEST/biblioteca" ] && [ -n "$(ls -A "$DEST/biblioteca" 2>/dev/null)" ] && mkdir -p "$EXTRA/biblioteca" && mv "$DEST/biblioteca/"* "$EXTRA/biblioteca/" 2>/dev/null
  [ -d "$DEST/modelos" ] && mv "$DEST/modelos" "$EXTRA/" 2>/dev/null
  mkdir -p "$EXTRA/biblioteca" "$EXTRA/modelos"
  printf '{"biblioteca": "%s", "modelos": "%s"}\n' "$EXTRA/biblioteca" "$EXTRA/modelos" > "$DEST/config.json.novo"
  if [ -f "$DEST/config.json" ]; then
    /usr/bin/plutil -replace biblioteca -string "$EXTRA/biblioteca" "$DEST/config.json" 2>/dev/null \
      && /usr/bin/plutil -replace modelos -string "$EXTRA/modelos" "$DEST/config.json" 2>/dev/null \
      || mv "$DEST/config.json.novo" "$DEST/config.json"
  else
    mv "$DEST/config.json.novo" "$DEST/config.json"
  fi
  rm -f "$DEST/config.json.novo"
fi

if ! command -v uv >/dev/null 2>&1 && [ ! -x "$HOME/.local/bin/uv" ]; then
  echo "  [2/5] Instalando o gerenciador uv..."
  curl -LsSf https://astral.sh/uv/install.sh | sh >/dev/null
fi
export PATH="$HOME/.local/bin:$PATH"
set -e
echo "  [3/5] Preparando o Python e a IA (usa a GPU do chip Apple)..."
uv venv -q --python 3.11 --allow-existing .venv
uv pip install -q --python .venv/bin/python torch
uv pip install -q --python .venv/bin/python -r requirements.txt
uv pip install -q --no-deps --python .venv/bin/python deeprhythm==0.0.13 nnaudio==0.3.3
uv cache clean >/dev/null 2>&1 || true
rm -rf "$UV_CACHE_DIR"
echo "  [4/5] Baixando os modelos de IA (cerca de 750 MB, só na primeira vez)..."
.venv/bin/python app/baixar_modelos.py
echo "  [5/5] Criando o aplicativo..."
.venv/bin/python app/instalar_atalhos.py
echo "$DEST" > "$LEMBRETE"
[ -d "/Applications/Estúdio Stems.app" ] && rm -rf "/Applications/Estúdio Stems.app"
[ -d "$HOME/Applications/Estúdio Stems.app" ] && rm -rf "$HOME/Applications/Estúdio Stems.app"
echo ""
echo "  Pronto! O SOMA Studios está na pasta Aplicativos e abre agora."
case "$DEST$EXTRA" in /Volumes/*) echo "  Lembre: o SSD precisa estar conectado para usar o app." ;; esac
echo "  Dica: arraste ele para o Dock. Você já pode apagar a pasta do zip."
sleep 2
open -a "$( [ -d "/Applications/SOMA Studios.app" ] && echo "/Applications/SOMA Studios.app" || echo "$HOME/Applications/SOMA Studios.app" )"
