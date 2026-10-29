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
