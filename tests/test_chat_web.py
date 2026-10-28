"""
tests/test_chat_web.py - Testa a interface web e a integração do chat de texto.
"""
from core.cerebro import JarvisCerebro
from interfaces.chat_web import criar_interface_gradio


def test_gradio_interface_criacao():
    cerebro = JarvisCerebro()
    app = criar_interface_gradio(cerebro)
    assert app is not None


def test_cerebro_processamento_chat_comandos_fixos():
    cerebro = JarvisCerebro()
    resposta = cerebro.processar_texto("Jarvis, volume em 40%")
    assert "40%" in resposta
    assert "senhor" in resposta.lower()
