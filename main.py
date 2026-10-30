"""
main.py - Ponto de entrada principal do assistente J.A.R.V.I.S.
Inicia por padrão a interface HUD estilo Homem de Ferro com a Orbe animada,
escuta por voz em segundo plano, ou opções legadas/demonstração.
"""
from __future__ import annotations

import argparse
import asyncio
import secrets
import socket
import sys
import threading
import urllib.request
from pathlib import Path

from core.cerebro import JarvisCerebro
from core.config_loader import ConfigManager


def _estado_hud_existente(porta: int) -> str:
    """Retorna livre, jarvis ou ocupada sem iniciar áudio nem ler dados sensíveis."""
    try:
        with socket.create_connection(("127.0.0.1", porta), timeout=0.3):
            pass
    except OSError:
        return "livre"

    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{porta}/", timeout=1.0) as resposta:
            pagina = resposta.read(65536)
        if b"J.A.R.V.I.S. - HUD Interface" in pagina:
            return "jarvis"
    except Exception:
        pass
    return "ocupada"


def main():
    parser = argparse.ArgumentParser(description="J.A.R.V.I.S. - Assistente Pessoal (Linux Mint)")
    parser.add_argument("--demo-hud", action="store_true", help="Inicia a interface HUD em modo demonstração")
    parser.add_argument("--gradio", action="store_true", help="Inicia a interface legada Gradio em http://127.0.0.1:7860")
    parser.add_argument("--voz", action="store_true", help="Inicia o modo de voz contínuo no terminal")
    parser.add_argument("--sem-janela", action="store_true", help="Inicia o servidor HUD sem abrir janela nativa")
    parser.add_argument("--porta", type=int, default=8765, help="Porta para o servidor HUD (default: 8765)")
    parser.add_argument("--sem-voz", action="store_true", help="Desativa escuta em background")

    args = parser.parse_args()

    print("==========================================================")
    print("⚡ Inicializando J.A.R.V.I.S. - MARK VII HUD Ativo")
    print("==========================================================")

    # 1. Modo Demonstração do HUD
    if args.demo_hud:
        from interface.demo import iniciar_demo
        iniciar_demo(porta=args.porta)
        return

    if not args.voz and not args.gradio:
        estado_hud = _estado_hud_existente(args.porta)
        if estado_hud == "jarvis":
            url_hud = f"http://127.0.0.1:{args.porta}/"
            print(f"[Jarvis] Já existe uma sessão ativa; reutilizando {url_hud}.")
            if not args.sem_janela:
                from interface.janela import GerenciadorJanela
                GerenciadorJanela(url=url_hud).abrir()
            return
        if estado_hud == "ocupada":
            raise SystemExit(
                f"[Jarvis] A porta {args.porta} já está ocupada por outro serviço. "
                "Encerre esse serviço ou inicie com --porta 8766."
            )

    config_mgr = ConfigManager()
    cerebro = JarvisCerebro(config_mgr=config_mgr)

    # 2. Modo Voz Contínuo no terminal
    if args.voz:
        print("[Jarvis] Iniciando modo de voz contínuo no terminal...")
        from voz.sessao import SessaoVoz
        sessao = SessaoVoz(cerebro=cerebro)
        sessao.iniciar_loop()
        return

    # 3. Modo Gradio (Legado)
    if args.gradio:
        print("[Jarvis] Iniciando interface Gradio...")
        from interfaces.chat_web import iniciar_servidor_web
        # O Gradio já captura o microfone em responder_audio. Iniciar também a
        # sessão contínua faz ambos processarem a mesma fala e duplica a resposta.
        iniciar_servidor_web(cerebro, porta=7860, bloquear=True)
        return

    # 4. Modo Principal Padrão: Interface HUD com Orbe Laranja + Servidor FastAPI/WebSocket
    import uvicorn
    from interface.janela import GerenciadorJanela
    from interface.servidor import ServidorHUD

    token = secrets.token_urlsafe(24)
    servidor_hud = ServidorHUD(token_sessao=token, cerebro=cerebro)
    sessao = None

    # Inicia escuta de voz em background
    if not args.sem_voz:
        try:
            from voz.sessao import SessaoVoz
            sessao = SessaoVoz(cerebro=cerebro)
            sessao.iniciar_em_background()
            print("[Jarvis] Escuta vocal ativa em segundo plano.")
        except Exception as e:
            print(f"[Jarvis] Escuta por voz em segundo plano desativada: {e}")

    url_hud = f"http://127.0.0.1:{args.porta}/?token={token}"
    print(f"[Jarvis] HUD disponível em: {url_hud}")

    # Abrir janela se não for --sem-janela
    if not args.sem_janela:
        janela = GerenciadorJanela(url=url_hud, config_mgr=config_mgr)
        threading.Thread(target=janela.abrir, daemon=True).start()

    # Iniciar servidor Uvicorn no loop de eventos
    config_uvicorn = uvicorn.Config(
        app=servidor_hud.app,
        host="127.0.0.1",
        port=args.porta,
        log_level="warning",
    )
    server = uvicorn.Server(config_uvicorn)

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    servidor_hud.iniciar_transmissao_eventos(loop)
    try:
        loop.run_until_complete(server.serve())
    except KeyboardInterrupt:
        # Uvicorn encerra o servidor normalmente; a sessão de voz também é
        # finalizada abaixo antes que o runtime de áudio seja descarregado.
        pass
    finally:
        if sessao is not None:
            sessao.parar()
        servidor_hud.parar()
        tarefas_pendentes = asyncio.all_tasks(loop)
        for tarefa in tarefas_pendentes:
            tarefa.cancel()
        if tarefas_pendentes:
            loop.run_until_complete(asyncio.gather(*tarefas_pendentes, return_exceptions=True))
        loop.close()


if __name__ == "__main__":
    main()
