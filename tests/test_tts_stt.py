"""
tests/test_tts_stt.py - Testes de TTS, áudios instantâneos e STT.
"""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

from core.cerebro import JarvisCerebro
from voz.stt import TranscritorVoz
from voz.tts import GeradorAudioPredefinido, SintetizadorVoz, TocadorAudio


def test_gerador_audios_predefinidos(tmp_path):
    gerador = GeradorAudioPredefinido(audio_dir=tmp_path / "audio")
    gerador.gerar_todos()

    assert (tmp_path / "audio" / "sim_senhor_1.wav").exists()
    assert (tmp_path / "audio" / "bom_dia_1.wav").exists()
    assert (tmp_path / "audio" / "boa_tarde_1.wav").exists()
    assert (tmp_path / "audio" / "boa_noite_1.wav").exists()
    assert (tmp_path / "audio" / "as_ordens.wav").exists()


def test_tocador_audio_interromper():
    tocador = TocadorAudio()
    mock_p = MagicMock()
    mock_p.poll.return_value = None
    tocador._processo_atual = mock_p
    mock_sd = SimpleNamespace(stop=MagicMock())

    with patch.dict("sys.modules", {"sounddevice": mock_sd}):
        tocador.interromper()

    mock_sd.stop.assert_called_once()
    mock_p.terminate.assert_called_once()
    assert tocador._processo_atual is None


def test_tocador_audio_bloqueante_aguarda_fim(tmp_path):
    arquivo = tmp_path / "resposta.wav"
    arquivo.touch()
    mock_sf = SimpleNamespace(read=MagicMock(return_value=(np.zeros((10, 1), dtype=np.float32), 16000)))
    mock_sd = SimpleNamespace(stop=MagicMock(), play=MagicMock(), wait=MagicMock())
    tocador = TocadorAudio()

    with patch.dict("sys.modules", {"soundfile": mock_sf, "sounddevice": mock_sd}):
        tocador.tocar_arquivo(arquivo, bloqueante=True)

    mock_sd.play.assert_called_once()
    mock_sd.wait.assert_called_once()
    assert tocador.ultimo_inicio_reproducao is not None


def test_stt_transcrever_com_funcao_mock():
    mock_stt_func = MagicMock(return_value="Jarvis aumente o volume")
    transcritor = TranscritorVoz(transcritor_custom=mock_stt_func)

    audio_dummy = np.zeros(16000, dtype=np.float32)
    texto = transcritor.transcrever(audio_dummy)
    assert texto == "Jarvis aumente o volume"
    mock_stt_func.assert_called_once()
    assert transcritor.ultima_latencia_ms is not None
    assert transcritor.ultima_latencia_ms >= 0


def test_cerebro_processar_audio():
    transcritor = TranscritorVoz(transcritor_custom=lambda a: "pausar musica")
    sintetizador = MagicMock()
    cerebro = JarvisCerebro(transcritor=transcritor, sintetizador=sintetizador)

    audio = np.random.uniform(-0.5, 0.5, 16000).astype(np.float32)
    resposta, transcrito = cerebro.processar_audio(audio)

    assert transcrito == "pausar musica"
    assert "feito" in resposta.lower() or "executado" in resposta.lower()
    sintetizador.falar_dinamico.assert_called_once()
