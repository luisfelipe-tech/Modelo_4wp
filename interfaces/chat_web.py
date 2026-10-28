"""
interfaces/chat_web.py - Interface web local em Gradio para o Jarvis.
Disponível em http://localhost:7860 com suporte a chat de texto, histórico,
estado do assistente e entrada de áudio.
"""
from __future__ import annotations

import gradio as gr
from typing import Any, List, Tuple
from core.cerebro import JarvisCerebro


def criar_interface_gradio(cerebro: JarvisCerebro) -> gr.Blocks:
    """Cria e retorna a aplicação Gradio estruturada."""

    custom_css = """
    .gradio-container {
        font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
    }
    .jarvis-header {
        text-align: center;
        margin-bottom: 1rem;
    }
    .jarvis-header h1 {
        color: #00d2ff;
        font-weight: 700;
        margin: 0;
    }
    .jarvis-header p {
        color: #8892b0;
        margin: 0.2rem 0;
    }
    """

    with gr.Blocks(title="J.A.R.V.I.S. - Assistente Pessoal") as demo:
        with gr.Column(elem_classes=["jarvis-header"]):
            gr.Markdown("# ⚡ J.A.R.V.I.S.")
            gr.Markdown("*(Just A Rather Very Intelligent System — Linux Mint Edition)*")

        with gr.Row():
            status_box = gr.Textbox(
                value="ouvindo",
                label="Estado do Assistente",
                interactive=False,
                max_lines=1,
                scale=3,
            )
            btn_mudo = gr.Button("🔇 Silenciar microfone", scale=1)
            btn_ouvir = gr.Button("🎙️ Voltar a ouvir", scale=1)

        chatbot = gr.Chatbot(
            label="Diálogo",
            height=480,
        )

        with gr.Row():
            msg_input = gr.Textbox(
                placeholder="Digite seu comando para o Jarvis...",
                label="Comando por texto",
                scale=5,
                lines=1,
            )
            btn_enviar = gr.Button("Enviar", variant="primary", scale=1)

        with gr.Row():
            audio_input = gr.Audio(
                sources=["microphone", "upload"],
                type="numpy",
                label="Comando por voz (microfone direto)",
            )

        # Ações
        def responder_texto(mensagem: str, historico: List[dict]):
            if not mensagem or not mensagem.strip():
                return "", historico, "ouvindo"
            
            # Adiciona mensagem do usuário
            novo_hist = list(historico)
            novo_hist.append({"role": "user", "content": mensagem})
            
            # Processa no cérebro
            resposta = cerebro.processar_texto(mensagem, canal="chat_web")
            novo_hist.append({"role": "assistant", "content": resposta})
            
            return "", novo_hist, "ouvindo"

        def responder_audio(audio_tuple, historico: List[dict]):
            if audio_tuple is None:
                return historico, "ouvindo"
            
            sr, dados = audio_tuple
            # Se o módulo de STT estiver conectado ao cérebro, processa
            if hasattr(cerebro, "processar_audio"):
                resposta, texto_transcrito = cerebro.processar_audio(dados, sr)
                novo_hist = list(historico)
                novo_hist.append({"role": "user", "content": f"🎙️ {texto_transcrito}"})
                novo_hist.append({"role": "assistant", "content": resposta})
                return novo_hist, "ouvindo"
            
            novo_hist = list(historico)
            novo_hist.append({"role": "assistant", "content": "Áudio recebido, senhor. O módulo STT está em carregamento."})
            return novo_hist, "ouvindo"

        def alternar_mudo():
            return "mudo"

        def alternar_ouvir():
            return "ouvindo"

        # Conectar eventos
        msg_input.submit(
            responder_texto,
            inputs=[msg_input, chatbot],
            outputs=[msg_input, chatbot, status_box],
        )
        btn_enviar.click(
            responder_texto,
            inputs=[msg_input, chatbot],
            outputs=[msg_input, chatbot, status_box],
        )
        audio_input.change(
            responder_audio,
            inputs=[audio_input, chatbot],
            outputs=[chatbot, status_box],
        )
        btn_mudo.click(alternar_mudo, outputs=[status_box])
        btn_ouvir.click(alternar_ouvir, outputs=[status_box])

    return demo


def iniciar_servidor_web(cerebro: JarvisCerebro, porta: int = 7860, bloquear: bool = False):
    """Inicia a interface Gradio restrita a localhost."""
    app = criar_interface_gradio(cerebro)
    app.launch(
        server_name="127.0.0.1",
        server_port=porta,
        share=False,
        prevent_thread_lock=not bloquear,
    )
    return app
