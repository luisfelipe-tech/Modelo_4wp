# Progresso J.A.R.V.I.S.
- Fase 1: resposta instantânea usa cache WAV e mantém espera bloqueante na sessão para evitar loopback.
- Fase 1, instrumentação de latência: evento `latencia` cobre captura finalizada, STT, cérebro e início de TTS.
- O marcador de fim de fala vem da detecção real do silêncio configurado.
- STT e TTS medem suas etapas com `time.perf_counter()`; métricas são publicadas em milissegundos.
- O painel Sistema não tem área apropriada para latência; HUD não foi alterada.
- Testes focados de voz/eventos: 31 aprovados, 0 falhas; 1 teste de diagnóstico de microfone não executado por bloqueio no acesso ao dispositivo.
- A suíte completa não foi executada, conforme instrução.
