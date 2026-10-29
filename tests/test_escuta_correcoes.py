"""Escuta: erros deixam de sumir, "Jarvis" sozinho espera o comando e a voz é checada no áudio certo."""
import sys
from unittest.mock import MagicMock

import numpy as np
import pytest

from autenticacao_voz import ResultadoAuth, SR
from voz import stt as stt_mod
from voz.sessao import SessaoVoz
from voz.stt import TranscritorVoz


def fala(seg=2.0, amp=0.2):
    t = np.arange(int(SR * seg)) / SR
    return (amp * np.sin(2 * np.pi * 180 * t)).astype(np.float32)


def _sessao(auth_ok=True, texto="que horas são"):
    cerebro = MagicMock()
    cerebro.obter_tratamento.return_value = "senhor"
    cerebro.processar_texto.return_value = "Hoje é quarta-feira."
    auth = MagicMock()
    auth.existe_perfil.return_value = True
    auth.autenticar.return_value = ResultadoAuth(auth_ok, "voz", "voz_reconhecida", "luis", 0.7)
    relogio = {"t": 5000.0}
    s = SessaoVoz(
        cerebro=cerebro, sintetizador=MagicMock(), autenticador=auth,
        transcritor=TranscritorVoz(transcritor_custom=lambda a: texto),
        relogio=lambda: relogio["t"],
    )
    s.ultima_sessao_ts = relogio["t"]  # já saudou há pouco: nada de saudação de abertura/modo conversa
    return s, cerebro, auth


def test_jarvis_sozinho_espera_e_executa_o_comando_seguinte():
    s, cerebro, _ = _sessao()
    s._ouvir_ate_silencio = MagicMock(return_value=fala(2.5))
    s.lidar_com_ativacao_wake_word("")  # só "Jarvis", sem comando na mesma frase
    s.sintetizador.falar_sim_senhor_instantaneo.assert_called_once()
    s._ouvir_ate_silencio.assert_called_once()
    cerebro.processar_texto.assert_called_once()
    assert cerebro.processar_texto.call_args[0][0] == "que horas são"


def test_jarvis_sozinho_sem_nada_dito_depois_nao_executa_nada():
    s, cerebro, _ = _sessao()
    s._ouvir_ate_silencio = MagicMock(return_value=np.zeros(SR, dtype=np.float32))
    s.lidar_com_ativacao_wake_word("")
    cerebro.processar_texto.assert_not_called()
    assert s.estado == "ouvindo"


def test_comando_na_mesma_frase_verifica_a_voz_no_audio_da_frase():
    s, cerebro, auth = _sessao()
    s._ouvir_segundos = MagicMock(side_effect=AssertionError("não deve gravar 1,5 s de silêncio depois"))
    audio_da_frase = fala(2.0)
    s.lidar_com_ativacao_wake_word("que horas são", audio_ativacao=audio_da_frase)
    assert auth.autenticar.call_args[0][0] is audio_da_frase
    cerebro.processar_texto.assert_called_once()


def test_voz_nao_reconhecida_nao_executa_o_comando():
    s, cerebro, _ = _sessao(auth_ok=False)
    s.lidar_com_ativacao_wake_word("que horas são", audio_ativacao=fala())
    cerebro.processar_texto.assert_not_called()


# ------------------------------------------------------------------ erros visíveis
def test_stt_sem_motor_avisa_o_motivo_uma_vez(monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "faster_whisper", None)  # simula "não instalado"
    monkeypatch.setattr(stt_mod, "_avisos_dados", set())
    t = TranscritorVoz()
    monkeypatch.setattr(t, "_obter_groq_key", lambda: None)
    assert t.transcrever(fala()) == ""
    assert t.transcrever(fala()) == ""
    saida = capsys.readouterr().out
    assert "faster-whisper indisponível" in saida and "pip install faster-whisper" in saida
    assert saida.count("faster-whisper indisponível") == 1  # não repete a cada fala


def test_microfone_com_falha_avisa_em_vez_de_fingir_silencio(monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "sounddevice", None)
    s = SessaoVoz(sintetizador=MagicMock(), autenticador=MagicMock(), cerebro=MagicMock())
    a1 = s._ouvir_segundos(0.5)
    a2 = s._ouvir_segundos(0.5)
    assert len(a1) == len(a2) == int(0.5 * SR) and not a1.any()
    saida = capsys.readouterr().out
    assert saida.count("Não consegui usar o microfone") == 1
