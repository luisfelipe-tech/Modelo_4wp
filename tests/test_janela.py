"""
tests/test_janela.py - Testes unitários do gerenciador de janelas e comandos fixos de interface.
"""
import threading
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


def test_venv_inclui_bindings_gtk_instalados_pelo_linux(tmp_path, monkeypatch):
    import sys
    import interface.janela as modulo

    raiz_sistema = tmp_path / "dist-packages"
    (raiz_sistema / "gi").mkdir(parents=True)
    monkeypatch.setattr(modulo, "_CAMINHOS_GI", (raiz_sistema,))
    monkeypatch.setattr(sys, "path", sys.path.copy())

    assert modulo._incluir_bindings_gtk_do_sistema()
    assert str(raiz_sistema) in sys.path


def test_abrir_webview_usa_thread_chamadora_e_indica_janela_nativa(monkeypatch):
    import sys
    from types import SimpleNamespace
    import interface.janela as modulo

    thread_janela = []
    webview = SimpleNamespace(
        create_window=lambda **_kwargs: object(),
        start=lambda **_kwargs: thread_janela.append(threading.current_thread()),
    )
    monkeypatch.setitem(sys.modules, "webview", webview)
    monkeypatch.setattr(modulo, "_incluir_bindings_gtk_do_sistema", lambda: True)
    configuracao = MagicMock()
    configuracao.obter_interface.return_value = {"modo_janela": "compacto"}
    janela = GerenciadorJanela(url="http://127.0.0.1:8765", config_mgr=configuracao)

    assert janela.abrir() is True
    assert thread_janela == [threading.current_thread()]


def test_tela_cheia_alterna_e_restauracao_sincroniza_janela():
    janela = GerenciadorJanela(url="http://127.0.0.1:8765")
    nativa = MagicMock()
    janela._janela_webview = nativa

    janela.definir_modo("tela_cheia")
    janela.definir_modo("tela_cheia")
    assert nativa.toggle_fullscreen.call_count == 1

    janela.definir_modo("compacto")
    assert nativa.toggle_fullscreen.call_count == 2
    nativa.resize.assert_called_with(1080, 720)
    assert nativa.on_top is False

    janela.definir_modo("widget")
    assert nativa.resize.call_args.args == (400, 480)
    assert nativa.on_top is True

    with pytest.raises(ValueError):
        janela.definir_modo("invalido")
