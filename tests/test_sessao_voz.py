"""
tests/test_sessao_voz.py - Testes da sessão de voz, ativação, cumprimentos,
modo conversa e autenticação integrada.
"""
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

from autenticacao_voz import ResultadoAuth
from core.cerebro import JarvisCerebro
from voz.sessao import SessaoVoz
from voz.wake_word import DetectorWakeWord


def test_detector_wake_word_frases():
    detector = DetectorWakeWord()

    ok, cmd = detector.detectar_no_texto("Jarvis, aumente o volume")
    assert ok is True
    assert cmd == "aumente o volume"

    ok, cmd = detector.detectar_no_texto("ei jarvis")
    assert ok is True
    assert cmd == ""

    ok, cmd = detector.detectar_no_texto("boa tarde a todos")
    assert ok is False

    # Novas ativações conversacionais
    ok, cmd = detector.detectar_no_texto("está me ouvindo Jarvis")
    assert ok is True

    ok, cmd = detector.detectar_no_texto("você está me ouvindo Jarvis")
    assert ok is True

    ok, cmd = detector.detectar_no_texto("me ouve Jarvis")
    assert ok is True

    ok, cmd = detector.detectar_no_texto("Jarvis, você está aí")
    assert ok is True


def test_abertura_sessao_saudacao_e_modo_conversa():
    mock_sintetizador = MagicMock()
    mock_auth = MagicMock()
    mock_auth.existe_perfil.return_value = True

    relogio = {"t": 1000.0}
    sessao = SessaoVoz(
        sintetizador=mock_sintetizador,
        autenticador=mock_auth,
        relogio=lambda: relogio["t"],
    )

    # Primeira ativação: deve saudar de acordo com o horário e entrar em modo conversa
    sessao.lidar_com_ativacao_wake_word()
    assert sessao.em_modo_conversa is True
    assert sessao.estado == "em conversa"
    mock_sintetizador.falar_saudacao_periodo.assert_called_once()

    # Segunda ativação logo em seguida (< 3h): deve responder apenas "Sim, senhor" instantâneo
    relogio["t"] += 120  # 2 minutos depois
    sessao.lidar_com_ativacao_wake_word()
    mock_sintetizador.falar_sim_senhor_instantaneo.assert_called_once_with(bloqueante=True)


def test_modo_conversa_dispensa():
    mock_sintetizador = MagicMock()
    mock_auth = MagicMock()
    mock_auth.existe_perfil.return_value = True

    sessao = SessaoVoz(sintetizador=mock_sintetizador, autenticador=mock_auth)
    sessao.em_modo_conversa = True
    sessao.definir_estado("em conversa")

    # Usuário dispensa
    resposta = sessao.processar_fala_usuario(
        np.zeros(16000, dtype=np.float32), texto_previamente_transcrito="obrigado jarvis, pode descansar"
    )
    assert sessao.em_modo_conversa is False
    assert sessao.estado == "ouvindo"
    assert "ordens" in resposta.lower()
    mock_sintetizador.falar_despedida.assert_called_once()


def test_controle_escuta_mudo():
    sessao = SessaoVoz()
    sessao.processar_fala_usuario(
        np.zeros(16000, dtype=np.float32), texto_previamente_transcrito="Jarvis, para de ouvir"
    )
    assert sessao.estado == "mudo"

    sessao.processar_fala_usuario(
        np.zeros(16000, dtype=np.float32), texto_previamente_transcrito="Jarvis, volta a ouvir"
    )
    assert sessao.estado == "ouvindo"


def test_autenticacao_feita_em_cada_fala():
    mock_auth = MagicMock()
    mock_auth.existe_perfil.return_value = True
    mock_auth.autenticar.return_value = ResultadoAuth(
        autenticado=True, metodo="voz", motivo="voz_reconhecida", usuario="Felipe", score=0.68
    )

    sessao = SessaoVoz(autenticador=mock_auth)
    sessao.processar_fala_usuario(
        np.zeros(16000, dtype=np.float32), texto_previamente_transcrito="volume em 50%"
    )
    mock_auth.autenticar.assert_called_once()
