# Progresso J.A.R.V.I.S.

## Fase 1, latência do áudio instantâneo (642144d): concluído
- `TocadorAudio` mantém WAVs em cache e inicia reprodução sem esperar por padrão.
- A sessão de voz solicita reprodução bloqueante para evitar captar o próprio áudio.
- Teste de latência mede o momento de chamada a `sounddevice.play` com áudio mockado.
- Cobertura inclui cache, reprodução sem espera e modo bloqueante.

## Fase 1, instrumentação de latência (958ff1e): concluído
- Evento `latencia` cobre captura finalizada, STT, cérebro e início de TTS, em milissegundos.
- O marcador de fim de fala vem da detecção real do silêncio configurado.
- STT e TTS medem suas etapas com `time.perf_counter()`.
- O painel Sistema não tem área apropriada para latência; HUD não foi alterada.

## Validação (terminal normal)
- Suíte completa: 147 aprovados, 0 falhas, 3 rodadas seguidas.

## Fase 1 — Interrupção da fala e cancelamento
- TTS pode ser interrompido por voz detectada durante reprodução ou por nova entrada do HUD.
- O tocador para `sounddevice` e encerra o processo externo ativo; a síntese Piper em biblioteca invalida a geração antes de reproduzir.
- O áudio bloqueante “Sim, senhor” fica protegido contra interrupção pelo microfone.
- Requisições compartilham token de cancelamento; respostas invalidadas não seguem para TTS nem para o chat.
- O barramento publica eventos `interrompido` com origem e etapas canceladas.
- Testes focados: 24 aprovados, 0 falhas; suíte completa e testes de bloqueio conhecidos não executados.

## Validação do Lote A (terminal normal)
- Suíte completa: 155 aprovados, 0 falhas, 3 rodadas seguidas, sem erro de PortAudio.
- Ajustes pós-Codex: fixture `_sem_audio_real` em tests/test_sessao_voz.py; asserções de test_piper_tts e test_integracao_completa atualizadas ao novo TTS.
- Pendente: estados reais (ouvindo/falando) e teste de servidor "resposta antiga não aparece depois da nova".

## Fase 1 — Lote B: HUD e estados reais
- Servidor ignora texto idêntico recebido dentro de 500 ms; testes de resposta antiga usam asyncio.Event sem threads de trabalho.
- Cada mensagem do HUD ganhou botão de cópia via Clipboard API com feedback temporário.
- Painel Sistema mostra as etapas e durações reais do evento `latencia`.
- Estado `ouvindo` depende da captura ativa; `falando` depende do início confirmado de reprodução.
- Validação focada: 21 aprovados; execução integral de `test_interface_hud.py` travou no primeiro teste de TestClient e foi interrompida.

## Validação do Lote B (terminal normal)
- Suíte completa: 160 aprovados, 0 falhas, 3 rodadas seguidas, sem erro de PortAudio.
- Ajuste pós-Codex: test_estados_completos_hud simula captura ativa e reprodução confirmada.
- Testes de TestClient (que travam no sandbox) validados só no terminal normal.
- Pendente: teste ao vivo (Sim senhor, estado ouvindo, linha de latência, botão copiar).

## Fase 2 — Conversas e contexto persistente
- Migração idempotente adiciona `conversas` e `mensagens` com chave estrangeira em cascata e `PRAGMA foreign_keys=ON` por conexão.
- Histórico oferece CRUD, leitura ordenada e busca FTS5 com fallback LIKE; tabela `memorias` permanece sem gravação automática.
- Servidor retoma a conversa mais recente, permite iniciar outra, grava cada entrada/resposta uma vez e envia até 12 mensagens anteriores ao cérebro.
- Cérebro inclui o contexto recente no texto enviado ao agente, sem tratar conteúdo histórico como novos comandos.
- Testes focados: 10 aprovados, 0 falhas; persistência validada com bancos temporários.
