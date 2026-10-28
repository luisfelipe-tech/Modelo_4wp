"""
interface/demo.py - Modo de demonstração visual do HUD do J.A.R.V.I.S.
Percorre todos os estados visuais em loop com eventos simulados, sem precisar de microfone ou IA.
Pode ser executado diretamente com: python -m interface.demo
"""
from __future__ import annotations

import asyncio
import os
import secrets
import sys
import threading
import time
import uvicorn
import webbrowser
from pathlib import Path

from core.eventos import barramento
from interface.servidor import ServidorHUD

PROJETO_DIR = Path(__file__).resolve().parent.parent


def executar_loop_simulacao():
    """Gera eventos artificiais para demonstrar visualmente todos os recursos do HUD."""
    time.sleep(2.0)  # Aguarda front-end carregar e conectar ao WebSocket

    while True:
        # 1. Estado ESPERA (permanece por pelo menos 20 segundos conforme solicitado)
        print("[Demo] Estado: ESPERA (respiração suave, 20 segundos)...")
        barramento.publicar("estado", "espera")
        barramento.publicar("tarefa", None)
        barramento.publicar("opcoes", None)
        barramento.publicar("sistema", {"cpu_percent": 14.5, "ram_percent": 32.1})
        barramento.publicar("modelo_em_uso", {"provedor": "local", "modelo": "qwen2.5:3b (Ollama)"})
        barramento.publicar("uso_do_dia", {"requisicoes": 0, "tokens": 0})
        
        # Simula pequenos ruídos de ambiente durante a espera
        for _ in range(20):
            ruido = (time.time() % 3) * 0.04
            barramento.publicar("nivel_voz_usuario", ruido)
            barramento.publicar("sistema", {"cpu_percent": 12.0 + (time.time() % 5), "ram_percent": 32.0})
            time.sleep(1.0)

        # 2. Estado ATIVAÇÃO ("Jarvis")
        print("[Demo] Estado: ATIVAÇÃO (brilho elevado)...")
        barramento.publicar("estado", "ativacao")
        barramento.publicar("mensagem", {"origem": "jarvis", "texto": "Sim, senhor. Em que posso auxiliá-lo?"})
        time.sleep(2.0)

        # 3. Estado OUVINDO (ondulações com a voz do usuário)
        print("[Demo] Estado: OUVINDO (ondulação reativa ao microfone)...")
        barramento.publicar("estado", "ouvindo")
        for nivel in [0.2, 0.45, 0.78, 0.92, 0.65, 0.35, 0.1]:
            barramento.publicar("nivel_voz_usuario", nivel)
            time.sleep(0.4)
        barramento.publicar("nivel_voz_usuario", 0.0)
        barramento.publicar("mensagem", {"origem": "usuario", "texto": "Jarvis, organize os relatórios da pasta downloads."})

        # 4. Estado AUTENTICANDO / AGUARDANDO SENHA (cadeado visual ativado)
        print("[Demo] Estado: AUTENTICANDO (cadeado visual em volta da orbe)...")
        barramento.publicar("estado", "autenticando")
        time.sleep(3.5)

        # 5. Estado PENSANDO / PROCESSANDO + TAREFA HUD
        print("[Demo] Estado: PROCESSANDO (anéis rápidos, tarefa iniciada)...")
        barramento.publicar("estado", "pensando")
        tarefa_demo = {
            "nome": "Organização e Backup de Relatórios",
            "etapa_atual": 1,
            "total_etapas": 3,
            "progresso": 33,
            "tempo_estimado": "cerca de 45 segundos",
            "tempo_decorrido": "12s",
            "status_etapas": [
                {"descricao": "Indexação e verificação de redundâncias", "status": "concluida"},
                {"descricao": "Estruturação de diretórios e cópias seguras", "status": "em_andamento"},
                {"descricao": "Validação de integridade e descarte seguro", "status": "pendente"},
            ],
        }
        barramento.publicar("tarefa", tarefa_demo)
        time.sleep(4.0)

        # 6. Estado FALANDO (amplitude de voz do Jarvis no Piper)
        print("[Demo] Estado: FALANDO (ondulação harmônica de fala)...")
        barramento.publicar("estado", "falando")
        barramento.publicar("mensagem", {"origem": "jarvis", "texto": "Encontrei 14 arquivos duplicados na pasta Downloads. Como deseja proceder?"})
        for nivel in [0.3, 0.65, 0.88, 0.72, 0.5, 0.2, 0.0]:
            barramento.publicar("nivel_voz_jarvis", nivel)
            time.sleep(0.35)

        # 7. Estado AGUARDANDO DECISÃO (pulsação regular com opções no HUD)
        print("[Demo] Estado: AGUARDANDO DECISÃO (opções interativas no painel)...")
        barramento.publicar("estado", "aguardando_decisao")
        opcoes_demo = [
            {
                "id": 1,
                "nome": "Mover duplicados para a lixeira (Recomendada)",
                "pros": "Garante recuperação imediata caso necessário",
                "contras": "Consome espaço temporário na lixeira",
                "recomendada": True,
            },
            {
                "id": 2,
                "nome": "Substituir silenciosamente",
                "pros": "Mais rápido, sem arquivos residuais",
                "contras": "Sem ponto de restauração automático",
                "recomendada": False,
            },
        ]
        barramento.publicar("opcoes", opcoes_demo)
        time.sleep(6.0)

        # 8. Estado MUDO / BLOQUEADO (brasa escura em tom laranja profundo, sem vermelho!)
        print("[Demo] Estado: MUDO / BLOQUEADO (brasa escura em laranja, nunca vermelho)...")
        barramento.publicar("opcoes", None)
        barramento.publicar("estado", "mudo")
        barramento.publicar("mensagem", {"origem": "jarvis", "texto": "Microfone pausado, senhor."})
        time.sleep(4.0)

        # 9. Estado ALERTA (pulso curto âmbar claro)
        print("[Demo] Estado: ALERTA (pulso âmbar claro)...")
        barramento.publicar("estado", "alerta")
        time.sleep(2.5)


def iniciar_demo(porta: int = 8765):
    print("==========================================================")
    print("⚡ J.A.R.V.I.S. - MODO DEMONSTRAÇÃO HUD DA ORBE (ORANGE)")
    print("==========================================================")
    
    token = secrets.token_urlsafe(24)
    servidor_hud = ServidorHUD(token_sessao=token)

    # Inicia thread de simulação de eventos
    t_sim = threading.Thread(target=executar_loop_simulacao, daemon=True)
    t_sim.start()

    url = f"http://127.0.0.1:{porta}/?token={token}"
    print(f"[Demo] Servidor HUD ativo em: {url}")
    print("[Demo] Abrindo no navegador local para visualização...")

    # Abrir navegador automaticamente
    try:
        from interface.janela import GerenciadorJanela
        janela = GerenciadorJanela(url=url)
        threading.Thread(target=janela.abrir, daemon=True).start()
    except Exception:
        webbrowser.open(url)

    # Inicia uvicorn
    config = uvicorn.Config(
        app=servidor_hud.app,
        host="127.0.0.1",
        port=porta,
        log_level="warning",
    )
    server = uvicorn.Server(config)
    
    # Conecta o barramento ao loop do uvicorn
    def iniciar_com_loop():
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        servidor_hud.iniciar_transmissao_eventos(loop)
        loop.run_until_complete(server.serve())

    iniciar_com_loop()


if __name__ == "__main__":
    porta = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 8765
    iniciar_demo(porta)
