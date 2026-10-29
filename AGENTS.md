# Contexto J.A.R.V.I.S.

- Projeto em `/home/felipe/Documentos/Javis`, criado por Luis Felipe Dantas da Costa.
- Linux Mint, Dell Inspiron i5-1235U, 8 GB RAM, Iris Xe, sem GPU dedicada.
- Stack: Python 3.12; FastAPI e WebSocket em `interface/servidor.py`; HUD em `interface/web` (`app.js`, `orbe.js`, `index.html`, `estilo.css`); pywebview em `interface/janela.py`.
- Núcleo em `core/`: cérebro, agente, memória, grafo, roteamento de modelos, pesquisa web, eventos, segurança, auditoria e rate limit.
- Voz em `voz/`: sessão, STT, TTS e wake word. Ferramentas em `ferramentas/`, incluindo controle de permissões Linux e comandos fixos. Autenticação de voz em `autenticacao_voz.py`; configurações em `config/*.yaml`.
- O servidor é a fonte única de mensagens do chat pelo evento `mensagem`; o front não deve renderizar uma mensagem do usuário duas vezes.
- Inspecione código e testes existentes antes de alterar; prefira mudanças localizadas e preserve funcionalidades.
- Não crie arquivos sem função real, integração e teste; reutilize módulos existentes. Não copie documentos externos para o repositório.
- Nunca leia, imprima ou versione `.env`, chaves ou senhas.
- Dados, métricas e estados da interface devem refletir eventos e metadados reais, sem valores fictícios.
- Teste cada item antes de declará-lo pronto e informe resultados aprovados, falhos e não executados.
- Solicite confirmação apenas para apagar arquivos, instalar pacotes no sistema, usar `sudo` ou alterar configurações globais.
- Faça um commit por entrega/fase. Atualize `docs/PROGRESSO.md` ao concluir cada fase; trabalhe somente na fase solicitada.
