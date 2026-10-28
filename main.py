"""
main.py - Ponto de entrada principal do assistente J.A.R.V.I.S.
Permite inicializar a interface web local (Gradio), modo de escuta por voz contínua,
ou o assistente de chaves.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from core.cerebro import JarvisCerebro
from core.config_loader import ConfigManager
from interfaces.chat_web import iniciar_servidor_web


def main():
    parser = argparse.ArgumentParser(description="J.A.R.V.I.S. - Assistente Pessoal")
    parser.add_argument("--chat", action="store_true", help="Inicia somente o chat web local")
    parser.add_argument("--voz", action="store_true", help="Inicia o modo de voz contínuo no terminal")
    parser.add_argument("--porta", type=int, default=7860, help="Porta para o chat web (default: 7860)")
    parser.add_argument("--sem-voz", action="store_true", help="Desativa escuta em background")

    args = parser.parse_args()

    print("==========================================================")
    print("⚡ Inicializando J.A.R.V.I.S. - Sistema Pessoal Ativo")
    print("==========================================================")

    config_mgr = ConfigManager()
    cerebro = JarvisCerebro(config_mgr=config_mgr)

    if args.voz:
        print("[Jarvis] Iniciando modo de voz contínuo no terminal...")
        from voz.sessao import SessaoVoz
        sessao = SessaoVoz(cerebro=cerebro)
        sessao.iniciar_loop()
        return

    # Padrão: Inicia a interface web (Gradio)
    print(f"[Jarvis] Interface web disponível em: http://127.0.0.1:{args.porta}")
    if not args.sem_voz:
        try:
            from voz.sessao import SessaoVoz
            sessao = SessaoVoz(cerebro=cerebro)
            sessao.iniciar_em_background()
            print("[Jarvis] Escuta por voz em segundo plano ativada.")
        except Exception as e:
            print(f"[Jarvis] Escuta por voz não pôde ser iniciada em segundo plano ({e}). Operando apenas via chat.")

    iniciar_servidor_web(cerebro, porta=args.porta, bloquear=True)


if __name__ == "__main__":
    main()
