# Atualização do Jarvis — voz Piper, sua voz e correções

Extraia este zip **por cima** da pasta do projeto (ex.: `~/Documentos/Javis`), aceitando substituir
os arquivos. Ele não contém `.venv`, `.git` nem seus dados.

## 1. Instalar a voz e o motor de escuta (uma vez)

```bash
cd ~/Documentos/Javis
sudo apt install -y espeak-ng ffmpeg
.venv/bin/pip install piper-tts faster-whisper      # separado do torch de propósito
.venv/bin/python3 baixar_voz.py                     # baixa pt_BR-faber-medium e regenera os 11 áudios
```

O `baixar_voz.py` termina falando "Olá, senhor. Todos os sistemas estão operacionais." Se ouvir isso,
a voz está funcionando. Para o reconhecimento de voz, instale também (pode demorar):

```bash
.venv/bin/pip install torch torchaudio --index-url https://download.pytorch.org/whl/cpu
.venv/bin/pip install speechbrain
```

## 2. Cadastrar a sua voz a partir do áudio do WhatsApp

```bash
.venv/bin/python3 autenticacao_voz.py --cadastrar-de-arquivo ~/Downloads/WhatsApp_Ptt_2026-10-28_at_19_06_25.ogg --usuario luis
```

Ele pede uma **senha só de números** (mínimo 4; você vai *falar* esses números quando ele pedir).
O áudio não é copiado; só ficam em `~/.jarvis/auth/` o "voice print" e o hash da senha.

Seu áudio tem ~11 s, mas só ~4,6 s são fala (o resto é silêncio) e foi gravado pelo celular. Isso
basta para começar, mas o microfone do PC soa diferente. **Rode em seguida:**

```bash
.venv/bin/python3 autenticacao_voz.py --refinar     # 5 frases ao vivo; recalibra limiar e volume
.venv/bin/python3 autenticacao_voz.py --testar      # mostra "reconhecida/diferente/longe" e o score ao vivo
```

Se a sua voz aparecer como "diferente", repita o `--refinar` em ambiente silencioso.

## 3. O que mudou

- **Voz**: Piper (`pt_BR-faber-medium`) no `tts.py`; o chat do HUD agora fala; até 3 frases por resposta;
  os bipes de 0,4 s são trocados por fala de verdade.
- **Pesquisa**: "pesquise / procure / busque X" chama a busca na web e resume em 2 frases (precisa de internet).
- **modo.yaml**: `direto` (sem a encenação de Plano/Opções). Diga "modo consultivo sempre" para voltar.
  O resumo consultivo agora executa o pedido de verdade e mostra o tempo real.
- **Acento**: "Opção 2" funciona. **"para"** só cancela se a frase for um pedido de parada.
- **Segurança**: "não confirmo" antes confirmava a ação (desligar/reiniciar). Agora cancela.
- **HUD**: o cérebro roda fora do loop async; o botão "Cancelar tudo" funciona durante uma tarefa lenta.
- **Escuta**: depois de "Jarvis" ele espera o comando até você terminar de falar; a voz é verificada no
  áudio da frase (antes usava 1,5 s de silêncio gravado depois); falhas do microfone e do Whisper
  aparecem no terminal em vez de sumirem.
- **Testes**: passam a usar uma cópia temporária de `config/` (antes gravavam `modo: consultivo`
  no seu `modo.yaml`).

## 4. Rodar

```bash
.venv/bin/python3 -m pytest -q        # 124 testes; o de volume só falha se o pactl não estiver instalado
.venv/bin/python3 main.py
```

Não testado aqui (precisa do seu hardware/internet): download da voz, microfone, Whisper, SpeechBrain
com a sua voz real e a busca DuckDuckGo.
