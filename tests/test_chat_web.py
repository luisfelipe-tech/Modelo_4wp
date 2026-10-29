"""
tests/test_chat_web.py - Testa a interface web e a integração do chat de texto.
"""
from types import SimpleNamespace
from unittest.mock import MagicMock

from core.cerebro import JarvisCerebro
from core.eventos import BarramentoEventos
from interfaces.chat_web import criar_interface_gradio
from interface.servidor import ServidorHUD


def test_gradio_interface_criacao():
    cerebro = JarvisCerebro()
    app = criar_interface_gradio(cerebro)
    assert app is not None


def test_cerebro_processamento_chat_comandos_fixos():
    cerebro = JarvisCerebro()
    resposta = cerebro.processar_texto("Jarvis, volume em 40%")
    assert "40%" in resposta
    assert "senhor" in resposta.lower()


def test_nova_requisicao_do_cerebro_invalida_a_anterior():
    cerebro = JarvisCerebro()

    primeira, anterior_cancelada = cerebro.iniciar_requisicao()
    segunda, anterior_cancelada_2 = cerebro.iniciar_requisicao()

    assert anterior_cancelada is False
    assert anterior_cancelada_2 is True
    assert primeira.is_set()
    assert not segunda.is_set()
    cerebro.finalizar_requisicao(primeira)
    cerebro.finalizar_requisicao(segunda)


def test_entrada_hud_publica_evento_ao_cancelar_requisicao_anterior(monkeypatch):
    cerebro = SimpleNamespace(sintetizador=SimpleNamespace(interromper=MagicMock(return_value=False)))
    server = ServidorHUD(cerebro=cerebro)
    bus = BarramentoEventos()
    eventos = []
    bus.inscrever(lambda tipo, dados: eventos.append((tipo, dados)))
    monkeypatch.setattr("interface.servidor.barramento", bus)

    primeira, central = server._iniciar_requisicao("hud")
    segunda, central2 = server._iniciar_requisicao("hud")
    server._finalizar_requisicao(primeira, central)
    server._finalizar_requisicao(segunda, central2)

    assert primeira.is_set()
    assert any(tipo == "interrompido" and dados["requisicao"] for tipo, dados in eventos)
