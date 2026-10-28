"""
tests/test_comandos_fixos.py - Testes unitários dos comandos fixos do sistema.
"""
import subprocess
from unittest.mock import MagicMock, patch

import pytest

from ferramentas.comandos_fixos import ExecutorComandosFixos, ComandoResultado


@pytest.fixture
def executor():
    mock_run = MagicMock(return_value=subprocess.CompletedProcess(args=[], returncode=0))
    return ExecutorComandosFixos(subproc_run=mock_run)


def test_comando_volume_aumentar(executor):
    res = executor.processar("Jarvis, aumenta o volume")
    assert res.reconhecido is True
    assert res.executado is True
    assert "Volume aumentado" in res.resposta
    executor.run.assert_called_once()


def test_comando_volume_definir_porcentagem(executor):
    res = executor.processar("volume em 65%")
    assert res.reconhecido is True
    assert res.executado is True
    assert "65%" in res.resposta


def test_comando_volume_silenciar(executor):
    res = executor.processar("Jarvis, silenciar som")
    assert res.reconhecido is True
    assert res.executado is True
    assert "silenciado" in res.resposta


def test_comando_musica_pause(executor):
    with patch.object(executor, "_comando_existe", return_value=True):
        res = executor.processar("pausar musica")
        assert res.reconhecido is True
        assert res.executado is True
        assert "executado" in res.resposta


def test_comando_musica_proxima(executor):
    with patch.object(executor, "_comando_existe", return_value=True):
        res = executor.processar("proxima musica")
        assert res.reconhecido is True
        assert res.executado is True


def test_comando_abrir_pasta(executor):
    with patch.object(executor, "_comando_existe", return_value=True):
        res = executor.processar("abrir a pasta documentos")
        assert res.reconhecido is True
        assert res.executado is True
        assert "documentos" in res.resposta.lower()


def test_comando_abrir_site(executor):
    with patch("webbrowser.open") as mock_web:
        res = executor.processar("abrir o github")
        assert res.reconhecido is True
        assert res.executado is True
        mock_web.assert_called_with("https://www.github.com")


def test_comando_bloquear_tela(executor):
    with patch.object(executor, "_comando_existe", return_value=True):
        res = executor.processar("bloquear tela")
        assert res.reconhecido is True
        assert res.executado is True
        assert "bloqueada" in res.resposta


def test_comando_desligar_exige_confirmacao_e_senha(executor):
    res = executor.processar("desligar o computador")
    assert res.reconhecido is True
    assert res.executado is False
    assert res.exige_confirmacao is True
    assert res.exige_senha is True
    assert res.acao_critica is True
    assert "desligar" == res.comando_pendente


def test_comando_nao_reconhecido(executor):
    res = executor.processar("Jarvis, qual é o sentido da vida?")
    assert res.reconhecido is False
    assert res.executado is False
