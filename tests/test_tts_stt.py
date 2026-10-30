"""
tests/test_tts_stt.py - Testes de TTS, áudios instantâneos e STT.
"""
from pathlib import Path
import threading
import time
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

from core.cerebro import JarvisCerebro
from core.eventos import barramento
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


def test_tocador_interrompe_reproducao_ativa(tmp_path):
    arquivo = tmp_path / "fala.wav"
    arquivo.touch()
    terminou = threading.Event()
    play = MagicMock()

    def parar_audio():
        if play.called:
            terminou.set()

    mock_sf = SimpleNamespace(read=MagicMock(return_value=(np.zeros((10, 1), dtype=np.float32), 16000)))
    mock_sd = SimpleNamespace(
        stop=MagicMock(side_effect=parar_audio),
        play=play,
        wait=MagicMock(side_effect=terminou.wait),
    )
    tocador = TocadorAudio()

    with patch.dict("sys.modules", {"soundfile": mock_sf, "sounddevice": mock_sd}):
        tocador.tocar_arquivo(arquivo)
        assert mock_sd.play.call_count == 1
        assert tocador.esta_tocando is True
        assert tocador.interromper() is True
        assert not tocador.esta_tocando

    assert mock_sd.stop.call_count == 2  # parada inicial do tocador e interrupção solicitada


def test_sim_senhor_bloqueante_nao_e_interrompido_pelo_microfone(tmp_path, monkeypatch):
    from voz.tts import SintetizadorVoz

    (tmp_path / "sim_senhor_1.wav").touch()
    monkeypatch.setattr("voz.tts.AUDIO_DIR", tmp_path)
    terminou = threading.Event()
    mock_sf = SimpleNamespace(read=MagicMock(return_value=(np.zeros((10, 1), dtype=np.float32), 16000)))
    mock_sd = SimpleNamespace(
        stop=MagicMock(),
        play=MagicMock(),
        wait=MagicMock(side_effect=terminou.wait),
    )
    sintetizador = SintetizadorVoz.__new__(SintetizadorVoz)
    sintetizador.tocador = TocadorAudio()
    sintetizador._lock_fala = threading.RLock()
    sintetizador._geracao_fala = 0
    sintetizador._fala_protegida = False

    with patch.dict("sys.modules", {"soundfile": mock_sf, "sounddevice": mock_sd}):
        worker = threading.Thread(
            target=sintetizador.falar_sim_senhor_instantaneo,
            kwargs={"bloqueante": True},
        )
        worker.start()
        limite = time.perf_counter() + 1.0
        while mock_sd.play.call_count == 0 and time.perf_counter() < limite:
            time.sleep(0.005)
        assert mock_sd.play.call_count == 1
        assert sintetizador.interromper() is False
        assert mock_sd.stop.call_count == 1  # somente a parada inicial do tocador
        terminou.set()
        worker.join(timeout=1.0)

    assert not worker.is_alive()
    mock_sd.wait.assert_called_once()


def test_stt_transcrever_com_funcao_mock():
    mock_stt_func = MagicMock(return_value="Jarvis aumente o volume")
    transcritor = TranscritorVoz(transcritor_custom=mock_stt_func)
    eventos = []
    remover = barramento.inscrever(lambda tipo, dados: eventos.append((tipo, dados)))

    try:
        audio_dummy = np.zeros(16000, dtype=np.float32)
        texto = transcritor.transcrever(audio_dummy)
    finally:
        remover()
    assert texto == "Jarvis aumente o volume"
    mock_stt_func.assert_called_once()
    assert transcritor.ultima_latencia_ms is not None
    assert transcritor.ultima_latencia_ms >= 0
    assert ("stt_status", {"status": "pronto", "motor": "transcritor personalizado"}) in eventos


def test_cerebro_processar_audio():
    transcritor = TranscritorVoz(transcritor_custom=lambda a: "pausar musica")
    sintetizador = MagicMock()
    cerebro = JarvisCerebro(transcritor=transcritor, sintetizador=sintetizador)

    audio = np.random.uniform(-0.5, 0.5, 16000).astype(np.float32)
    resposta, transcrito = cerebro.processar_audio(audio)

    assert transcrito == "pausar musica"
    assert "feito" in resposta.lower() or "executado" in resposta.lower()
    sintetizador.falar_dinamico.assert_called_once()
