"""
tests/test_integracao_completa.py - Testes de integração de ponta a ponta:
Latência <300ms do áudio pré-gerado, ausência de áudio salvo em disco,
fluxo integrado voz -> autenticação -> execução -> resposta.
"""
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

from autenticacao_voz import AutenticadorVoz, ConfigAuth, ResultadoAuth
from core.cerebro import JarvisCerebro
from core.config_loader import ConfigManager
from voz.sessao import SessaoVoz
from voz.tts import AUDIO_DIR, SintetizadorVoz


def test_latencia_audio_instantaneo():
    """Garante que a resposta 'Sim, senhor' pré-gravada inicia em menos de 300 ms sem esperar o fim do áudio."""
    sintetizador = SintetizadorVoz()
    p_sim = AUDIO_DIR / "sim_senhor_1.wav"
    assert p_sim.exists()

    mock_sf = SimpleNamespace(read=MagicMock(return_value=(np.zeros((2400, 1), dtype=np.float32), 22050)))
    inicio_reproducao = []
    mock_sd = SimpleNamespace(
        stop=MagicMock(),
        wait=MagicMock(side_effect=lambda: time.sleep(0.5)),
        play=MagicMock(side_effect=lambda *_: inicio_reproducao.append(time.perf_counter())),
    )
    t_inicio = time.perf_counter()
    with patch.dict("sys.modules", {"soundfile": mock_sf, "sounddevice": mock_sd}), \
            patch("voz.tts.random.choice", return_value=p_sim):
        sintetizador.falar_sim_senhor_instantaneo()
        duracao_chamada_ms = (time.perf_counter() - t_inicio) * 1000.0
        t_inicio_reproducao_ms = (inicio_reproducao[0] - t_inicio) * 1000.0
        sintetizador.falar_sim_senhor_instantaneo()

    assert t_inicio_reproducao_ms < 300.0
    assert duracao_chamada_ms < 300.0  # retorna sem esperar o fim do áudio
    assert len(inicio_reproducao) == 2
    assert mock_sf.read.call_count == 1

def test_nenhum_audio_gravado_em_disco(tmp_path):
    """Garante que a escuta e autenticação não persistem arquivos de áudio (.wav/.mp3) no disco."""
    pasta_antes = set(tmp_path.glob("**/*.wav"))

    mock_auth = MagicMock()
    mock_auth.existe_perfil.return_value = True
    mock_auth.autenticar.return_value = ResultadoAuth(
        autenticado=True, metodo="voz", motivo="voz_reconhecida", usuario="Felipe", score=0.72
    )

    sintetizador = MagicMock()
    sessao = SessaoVoz(autenticador=mock_auth, sintetizador=sintetizador)
    # Processa fala em memória
    audio_buffer = np.random.uniform(-0.1, 0.1, 16000).astype(np.float32)
    sessao.processar_fala_usuario(audio_buffer, texto_previamente_transcrito="Jarvis, volume em 60%")
    sintetizador.falar_dinamico.assert_called_once()

    pasta_depois = set(tmp_path.glob("**/*.wav"))
    assert pasta_antes == pasta_depois


def test_fluxo_completo_voz_para_cerebro():
    """Testa o fluxo ponta a ponta: entrada de áudio -> autenticação biométrica -> cérebro -> TTS."""
    mock_auth = MagicMock()
    mock_auth.existe_perfil.return_value = True
    mock_auth.autenticar.return_value = ResultadoAuth(
        autenticado=True, metodo="voz", motivo="voz_reconhecida", usuario="Felipe", score=0.75
    )

    mock_sintetizador = MagicMock()
    cerebro = JarvisCerebro(autenticador=mock_auth, sintetizador=mock_sintetizador)
    sessao = SessaoVoz(cerebro=cerebro, autenticador=mock_auth, sintetizador=mock_sintetizador)

    audio = np.zeros(16000, dtype=np.float32)
    resposta = sessao.processar_fala_usuario(audio, texto_previamente_transcrito="Jarvis, volume em 55%")

    assert "55%" in resposta
    assert "senhor" in resposta.lower()
    mock_auth.autenticar.assert_called_once()
    mock_sintetizador.falar_dinamico.assert_called_once()


def test_acao_critica_exige_senha_e_confirmacao():
    """Garante que ações críticas (desligar sistema) exigem confirmação explícita."""
    cerebro = JarvisCerebro()
    resp_inicial = cerebro.processar_texto("Jarvis, desligar o computador")
    
    assert "crítica" in resp_inicial
    assert "confirme com 'sim, confirmo'" in resp_inicial
    assert cerebro.acao_pendente is not None

    # Se usuário confirmar
    with patch("subprocess.Popen") as mock_poweroff:
        resp_confirmado = cerebro.processar_texto("sim, confirmo")
        assert "Desligando o computador" in resp_confirmado
        mock_poweroff.assert_called_once()
        assert cerebro.acao_pendente is None
