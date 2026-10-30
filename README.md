# ⚡ J.A.R.V.I.S. (Linux Mint Edition)

Assistente pessoal inspirado no Jarvis do Homem de Ferro, construído em Python para Linux Mint (CPU Intel i5, sem GPU dedicada). Controlado por **voz** e por **chat web local**, com biometria vocal contínua, fallback resiliente de LLMs e modos de execução direto e consultivo.

---

## 🚀 1. Instalação

Abra o terminal na pasta do projeto e execute o script de instalação automatizado:

```bash
chmod +x instalar.sh
./instalar.sh
```

O instalador:
1. Instala os utilitários de sistema (`playerctl`, `espeak-ng`, `ffmpeg`, etc.).
2. Cria o ambiente virtual Python (`.venv`) e instala os pacotes com PyTorch versão CPU (leve).
3. Prepara a pasta de segurança e áudios pré-gravados em `assets/audio/`.
4. Garante o arquivo `.env` seguro com permissão `600`.

---

## 🎙️ 2. Primeiro Uso: Cadastro de Voz e Senha

Na primeira vez em que o assistente for executado (ou ao acionar via terminal), ele aprenderá a sua voz e solicitará a sua senha falada de administrador:

```bash
source .venv/bin/activate
python autenticacao_voz.py --cadastrar
```

- **Como funciona**: O Jarvis solicitará o seu nome de usuário (ex.: "Felipe"), pedirá que você diga uma senha numérica de administrador (com confirmação repetida) e captará 5 frases para criar sua impressão vocal (*voice print*).
- **Segurança**: Nenhum áudio é salvo em disco. A senha é gravada apenas como hash scrypt com salt em `~/.jarvis/auth/` (permissão `600`).
- **Reset**: Se desejar refazer o cadastro do zero, execute:
  ```bash
  python autenticacao_voz.py --resetar
  ```

---

## 🎚️ 3. Como Calibrar o Reconhecimento de Voz

Para verificar a sensibilidade do microfone e a proximidade da sua voz ao vivo:

```bash
python autenticacao_voz.py --testar
```

- Fale normalmente ao microfone. Você verá na tela o status em tempo real: `reconhecida`, `longe`, `diferente` ou `desconhecida`, acompanhado do score e nível em decibéis (dB).
- **Ajuste fino**: Se o Jarvis pedir senha com muita frequência, reduza ligeiramente o valor de `limiar_alto` no perfil do usuário (`~/.jarvis/auth/perfil.json`). Se estiver muito permissivo com vozes de outras pessoas, aumente o valor.

---

## 🔑 4. Como Configurar as Chaves de API (Depois)

O Jarvis funciona offline com comandos fixos e o **Qwen3 1.7B pelo Ollama** (`qwen3:1.7b`), configurado para até 40.960 tokens de contexto. Essa variante ocupa cerca de 1,4 GB no catálogo do Ollama e prioriza manter espaço de RAM para o sistema num notebook de 8 GB. Quando você quiser adicionar provedores em nuvem (Groq, Google Gemini, OpenRouter), execute o assistente interativo:

```bash
python -m jarvis.configurar_chaves
```

Ou simplesmente diga por voz ou no chat:
> *"Jarvis, configurar chave do Groq"*

O assistente abrirá o link onde você cria a chave gratuita, testará a conexão na hora e gravará no `.env`. **O Jarvis passa a usar o provedor imediatamente, sem precisar reiniciar!**

---

## 🖥️ 5. Como Iniciar o Assistente

Ative o ambiente virtual e execute o ponto de entrada principal:

```bash
source .venv/bin/activate

# Modo Completo: Interface HUD + Escuta de Voz (padrão recomendado)
python main.py

# Demo visual da orbe — avalia a interface sem precisar de voz ou IA:
python main.py --demo-hud

# Apenas voz no terminal (sem interface gráfica):
python main.py --voz

# Interface gráfica HUD sem abrir janela nativa (usa o navegador):
python main.py --sem-janela

# Modo legado Gradio (disponível em http://localhost:7860):
python main.py --gradio
```

### Atalho próprio no Linux Mint

Depois de instalar as dependências, registre o J.A.R.V.I.S. no menu de aplicativos da sua sessão:

```bash
./instalar_atalho_desktop.sh
```

O atalho usa o ambiente virtual e o `main.py` deste checkout, instala o ícone SVG na pasta de ícones do usuário e inicia a janela pywebview (com os fallbacks já configurados). Ele não instala pacotes nem altera arquivos do sistema.

### Opcional: Início automático no login (Systemd)
Para que o Jarvis inicie automaticamente sempre que você entrar no Linux Mint:
```bash
mkdir -p ~/.config/systemd/user
cp jarvis.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now jarvis.service
```

---

## 🌐 6. Interface HUD — A Orbe do Jarvis

A interface gráfica padrão exibe uma **orbe animada em laranja** inspirada no filme, que reage aos estados da conversa em tempo real.

### Visão geral

| Elemento | Descrição |
|---|---|
| **Orbe central** | Esfera de partículas 3D em Canvas 2D. Nunca estática — sempre respirando e viva. |
| **Painel lateral** | Telemetria em tempo real: estado, tarefa em andamento, modelo em uso, consumo CPU/RAM. |
| **Chat embutido** | Digite comandos no rodapé — entra no mesmo pipeline de voz e segurança. |
| **Opções clicáveis** | No modo consultivo, as opções aparecem como botões; clique para escolher. |

### Estados da orbe (todos em laranja)

| Estado | Comportamento visual |
|---|---|
| **Espera** | Respiração lenta, brilho suave, partículas à deriva. |
| **Ativação** | Expansão rápida, pulso de luz brilhante. |
| **Ouvindo** | Partículas reagem ao volume do microfone em tempo real. |
| **Autenticando** | Rotação mais rápida, ícone de cadeado sobreposto na orbe. |
| **Processando** | Espiral de partículas, brilho médio pulsante. |
| **Falando** | Partículas reagem à amplitude do áudio do TTS. |
| **Mudo** | Brilho muito baixo, quase estático. |
| **Alerta** | Pulso de âmbar vivo, expansão e contração. |

### Comandos de voz da janela

| Comando | Ação |
|---|---|
| *"Jarvis, modo tela cheia"* | Interface em tela cheia |
| *"Jarvis, modo compacto"* | Painel lateral reduzido |
| *"Jarvis, modo widget"* | Orbe mínima sempre no topo |
| *"Jarvis, esconda a interface"* | Oculta a janela |
| *"Jarvis, mostre a interface"* | Restaura a janela |
| *"Jarvis, mude a cor para azul"* | Altera o matiz da orbe |

### Configuração da interface

Edite `config/interface.yaml` para ajustar o comportamento:

```yaml
cor_base: laranja          # paleta padrão
matiz_graus: 28            # matiz HSL (20-35 = laranja puro)
max_particulas: 900        # 600-1500 (reduza se a CPU esquentar)
fps_alvo: 60               # frames por segundo alvo
limite_cpu_adaptativo: true # reduz partículas automaticamente se CPU > 80%
porta: 8765                # porta do servidor local WebSocket
```

---

### Comandos Imediatos do Sistema (Sem gastar tokens / Sem LLM)
- *"Jarvis, aumenta o volume em 15%"*
- *"Volume em 50%"* / *"Silenciar"* / *"Desmutar"*
- *"Toca Bohemian Rhapsody"* / *"Pausar música"* / *"Próxima música"*
- *"Abrir o navegador"* / *"Abrir a pasta Documentos"* / *"Abrir o GitHub"*
- *"Bloquear tela"*
- *"Desligar computador"* *(Ação crítica: pede confirmação 'sim, confirmo' e senha)*

### Modo Consultivo (Tarefas complexas)
- *"Jarvis, organize os meus arquivos na pasta Downloads"*
  - O Jarvis apresentará o **Plano com etapas** e **Tempo estimado** ("cerca de 40 segundos").
  - Apresentará as **Opções** (com prós e contras e recomendação) e **aguardará** sua escolha antes de tocar em qualquer arquivo.
  - Você pode responder: *"A recomendada"*, *"A primeira"*, *"Opção 2"* ou *"Cancela tudo"*.

### Personalização por Voz (Nível 1, 2 e 3)
- **Nível 1 (Regras)**:
  - *"Jarvis, a partir de agora nunca use abreviações"*
  - *"Jarvis, quais são as minhas regras?"*
  - *"Jarvis, esquece aquela regra sobre abreviações"*
- **Nível 2 (Macros)**:
  - *"Jarvis, cria o comando 'modo foco': volume em 20%, abrir youtube"*
  - Execução: *"Executar modo foco"*
- **Nível 3 (Novas ferramentas em código Python)**:
  - *"Jarvis, aprenda a limpar o cache temporário do sistema"*
  - O Jarvis escreve o código em `ferramentas_geradas/`, valida a sintaxe via AST, exibe o código no chat e pede confirmação por texto + senha.
  - Para reverter: *"Jarvis, desfaz a última mudança"* (reverte automaticamente no Git).
- **Tratamento e Personalidade**:
  - *"Jarvis, me chame de chefe"*
  - *"Jarvis, volte ao automático"* / *"Modo consultivo sempre"*
  - *"Jarvis, para de ouvir"* (modo mudo) / *"Jarvis, volta a ouvir"*
  - *"Jarvis, quanto já usei hoje?"* (exibe resumo de requisições e tokens por modelo)

---

## 🛡️ Auditoria e Logs
Todos os eventos de segurança, autenticações de voz, alterações de regras e comandos executados são registrados estruturadamente em `logs/auditoria.log`.
