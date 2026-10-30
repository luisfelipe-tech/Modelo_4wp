#!/usr/bin/env bash
# ==============================================================================
# instalar.sh - Script de instalação e configuração do Jarvis no Linux Mint
# ==============================================================================
set -e

DIR_RAIZ="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$DIR_RAIZ"

echo "=========================================================="
echo "    Iniciando instalação do assistente Jarvis (pt-BR)     "
echo "=========================================================="

# 1. Dependências do sistema (apt)
echo "[1/7] Verificando dependências do sistema..."
PACOTES_SISTEMA="playerctl espeak-ng ffmpeg portaudio19-dev libasound2-dev git curl python3-pip python3-venv"
# Pacotes opcionais para interface HUD com pywebview/GTK (se não instalarem, o
# Chromium é usado como fallback automaticamente)
PACOTES_HUD="python3-gi gir1.2-webkit2-4.0 gir1.2-gtk-3.0 libgtk-3-0"

if command -v apt-get > /dev/null 2>&1; then
    if sudo -n true 2>/dev/null; then
        echo "Instalando pacotes do sistema via sudo apt..."
        sudo apt-get update -y && sudo apt-get install -y $PACOTES_SISTEMA
        echo "Instalando dependências opcionais do HUD (pywebview/GTK)..."
        sudo apt-get install -y $PACOTES_HUD || echo "  Aviso: pacotes GTK/WebKit não instalados — o HUD usará o Chromium como janela."
    else
        echo "Aviso: Sudo sem senha não disponível. Tentando instalar pacotes necessários com sudo..."
        sudo apt-get update -y && sudo apt-get install -y $PACOTES_SISTEMA || echo "Prossiga manualmente caso algum pacote falte."
        sudo apt-get install -y $PACOTES_HUD || echo "  Aviso: pacotes HUD opcionais não instalados (chromium será o fallback)."
    fi
fi

# 2. Criação do ambiente virtual Python
echo "[2/7] Configurando ambiente virtual Python..."
if [ ! -d ".venv" ]; then
    python3 -m venv .venv || python3 -m venv --without-pip .venv
fi

# Garantir pip atualizado no .venv
if [ ! -f ".venv/bin/pip" ]; then
    curl -sS https://bootstrap.pypa.io/get-pip.py | .venv/bin/python3
fi
.venv/bin/pip install --upgrade pip setuptools wheel

# 3. Instalação de pacotes Python essenciais
echo "[3/7] Instalando pacotes Python essenciais..."
.venv/bin/pip install \
    pytest numpy pyyaml requests python-dotenv pydantic \
    gradio sounddevice scipy \
    fastapi "uvicorn[standard]" websockets pywebview psutil

echo "[4/7] Instalando PyTorch (versão CPU para economia de RAM) e SpeechBrain..."
# Voz e escuta primeiro: se o PyTorch falhar mais abaixo, estes já estão instalados.
.venv/bin/pip install piper-tts faster-whisper ollama
.venv/bin/pip install torch torchaudio --index-url https://download.pytorch.org/whl/cpu \
    || echo "Aviso: PyTorch não instalou. A biometria de voz fica indisponível até você rodar de novo."
.venv/bin/pip install speechbrain \
    || echo "Aviso: speechbrain não instalou. A biometria de voz fica indisponível."

# 4. Criação de pastas necessárias
echo "[5/7] Criando estrutura de pastas locais..."
mkdir -p assets/audio config core voz ferramentas ferramentas_geradas logs tests interface/web ~/.jarvis/auth

# 5. Configurar .env a partir de .env.example se não existir
if [ ! -f ".env" ]; then
    cp .env.example .env
    chmod 600 .env
    echo ".env criado a partir de .env.example com permissão 600."
fi

# 6. Verificação do Ollama
echo "[6/7] Verificando Ollama..."
if ! command -v ollama > /dev/null 2>&1; then
    echo "Ollama não encontrado. Para instalar execute: curl -fsSL https://ollama.com/install.sh | sh"
else
    echo "Ollama instalado. Baixando modelo local recomendado para 8 GB de RAM (qwen3:1.7b)..."
    ollama pull qwen3:1.7b || echo "Certifique-se de que o serviço ollama esteja rodando ('ollama serve')."
fi

# 7. Baixar a voz do Jarvis (Piper) e gerar os áudios de ativação/saudação
echo "[7/7] Baixando a voz do Jarvis e gerando áudios de ativação..."
.venv/bin/python3 baixar_voz.py || echo "Aviso: a voz não foi baixada. Rode depois: .venv/bin/python3 baixar_voz.py"

echo "=========================================================="
echo "    Instalação concluída com sucesso!                     "
echo ""
echo "    Para iniciar com interface HUD (padrão):"
echo "      source .venv/bin/activate && python main.py"
echo ""
echo "    Para demo visual da orbe sem voz/IA:"
echo "      source .venv/bin/activate && python main.py --demo-hud"
echo ""
echo "    Interface legada Gradio:"
echo "      source .venv/bin/activate && python main.py --gradio"
echo "=========================================================="
