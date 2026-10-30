#!/usr/bin/env bash
set -euo pipefail

PROJETO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PYTHON_BIN="$PROJETO_DIR/.venv/bin/python"
if [[ ! -x "$PYTHON_BIN" ]]; then
  echo "Ambiente virtual não encontrado. Execute ./instalar.sh primeiro." >&2
  exit 1
fi

APPS_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
ICONS_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps"
mkdir -p "$APPS_DIR" "$ICONS_DIR"
install -m 644 "$PROJETO_DIR/assets/jarvis.svg" "$ICONS_DIR/jarvis.svg"
cat > "$APPS_DIR/jarvis.desktop" <<EOF
[Desktop Entry]
Version=1.0
Type=Application
Name=J.A.R.V.I.S.
GenericName=Assistente pessoal
Comment=Assistente local com voz, chat e modelos locais
Exec=$PYTHON_BIN $PROJETO_DIR/main.py
Path=$PROJETO_DIR
Icon=jarvis
Terminal=false
Categories=Utility;
StartupNotify=true
StartupWMClass=J.A.R.V.I.S. HUD
EOF
chmod 644 "$APPS_DIR/jarvis.desktop"
echo "Atalho criado em: $APPS_DIR/jarvis.desktop"
echo "Você pode iniciar J.A.R.V.I.S. pelo menu de aplicativos do Linux Mint."
