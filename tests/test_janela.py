"""
tests/test_janela.py - Testes unitários do gerenciador de janelas e comandos fixos de interface.
"""
from unittest.mock import MagicMock, patch

import pytest

from core.eventos import barramento
from ferramentas.comandos_fixos import ExecutorComandosFixos
from interface.janela import GerenciadorJanela


def test_comandos_fixos_janela_modos():
    executor = ExecutorComandosFixos()
    eventos_recebidos = []
    desinscrever = barramento.inscrever(lambda tipo, dados: eventos_recebidos.append((tipo, dados)))

    # Modo Tela Cheia
    res = executor.processar("Jarvis, modo tela cheia")
    assert res.reconhecido is True
    assert res.executado is True
    assert ("janela", {"acao": "tela_cheia"}) in eventos_recebidos

    # Modo Widget
    res = executor.processar("Jarvis, modo widget")
    assert res.reconhecido is True
    assert ("janela", {"acao": "widget"}) in eventos_recebidos

    # Ocultar
    res = executor.processar("esconda a interface")
    assert res.reconhecido is True
    assert ("janela", {"acao": "ocultar"}) in eventos_recebidos

    # Mostrar
    res = executor.processar("mostre a interface")
    assert res.reconhecido is True
    assert ("janela", {"acao": "mostrar"}) in eventos_recebidos

    desinscrever()


def test_comando_fixo_mudar_cor():
    executor = ExecutorComandosFixos()
    eventos_recebidos = []
    desinscrever = barramento.inscrever(lambda tipo, dados: eventos_recebidos.append((tipo, dados)))

    res = executor.processar("Jarvis, mude a cor para azul")
    assert res.reconhecido is True
    assert res.executado is True
    assert ("cor", {"cor_base": "azul", "matiz_graus": 210}) in eventos_recebidos

    desinscrever()


def test_gerenciador_janela_modos(tmp_path):
    janela = GerenciadorJanela(url="http://127.0.0.1:8765")
    
    resp_widget = janela.definir_modo("widget")
    assert "widget" in resp_widget
    assert janela.modo_atual == "widget"

    resp_ocultar = janela.ocultar()
    assert "ocultada" in resp_ocultar
    assert janela.visivel is False

    resp_mostrar = janela.mostrar()
    assert "restaurada" in resp_mostrar
    assert janela.visivel is True
