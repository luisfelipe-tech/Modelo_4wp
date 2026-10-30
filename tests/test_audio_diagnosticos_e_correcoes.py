"""
tests/test_audio_diagnosticos_e_correcoes.py - Testes de estados de voz, diagnósticos e correções de áudio.
"""
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
import numpy as np
import pytest
from core.cerebro import JarvisCerebro
from core.eventos import barramento
from core.roteador_modelos import RoteadorModelos
from ferramentas.comandos_fixos import ExecutorComandosFixos
from voz.sessao import SessaoVoz


def test_estados_completos_hud():
    sessao = SessaoVoz()
    estados_publicados = []

    def escutar(tipo, dados):
        if tipo == "estado":
            estados_publicados.append(dados)

    cancelar = barramento.inscrever(escutar)
    try:
        sessao.definir_estado("repouso")
        sessao._captura_microfone_ativa = True  # captura real aberta
        sessao.definir_estado("escuta")
        sessao._captura_microfone_ativa = False
        sessao.definir_estado("transcricao")
        sessao.definir_estado("processamento")
        sessao.definir_estado("execucao")
        sessao.definir_estado("fala")
        assert "falando" not in estados_publicados  # sem reprodução confirmada
        sessao.estado = "fala"
        sessao._reproducao_tts_confirmada = True  # reprodução realmente iniciada
        sessao.definir_estado("fala")
        sessao.definir_estado("erro")

        assert "espera" in estados_publicados
        assert "ouvindo" in estados_publicados
        assert "transcricao" in estados_publicados
        assert "pensando" in estados_publicados
        assert "execucao" in estados_publicados
        assert "falando" in estados_publicados
        assert "erro" in estados_publicados
    finally:
        cancelar()


def test_comandos_fixos_resposta_imediata_escuta():
    executor = ExecutorComandosFixos()
    
    res1 = executor.processar("Você está me ouvindo, Jarvis?")
    assert res1.reconhecido is True
    assert "estou ouvindo com clareza" in res1.resposta

    res2 = executor.processar("Jarvis, teste de microfone")
    assert res2.reconhecido is True
    assert "reconhecimento de voz estão ativos" in res2.resposta

    res3 = executor.processar("Jarvis, teste de som")
    assert res3.reconhecido is True
    assert "Reprodução de áudio" in res3.resposta


def test_diagnostico_microfone(monkeypatch):
    sessao = SessaoVoz()
    amostra = np.full((32000, 1), 0.05, dtype=np.float32)
    modulo_audio = SimpleNamespace(rec=MagicMock(return_value=amostra), wait=MagicMock())
    # Injetar o mock evita importar PortAudio, cujo probe de dispositivos
    # bloqueia neste ambiente sem placa de som exposta ao container.
    monkeypatch.setitem(sys.modules, "sounddevice", modulo_audio)

    diag = sessao.testar_microfone(segundos=2.0)
    assert diag["sucesso"] is True
    assert diag["rms"] > 0
    assert diag["status"] in ["excelente", "adequado"]
    assert "Microfone ativo" in diag["mensagem"]


def test_roteador_system_prompt_representa_capacidades_com_honestidade():
    roteador = RoteadorModelos()
    mensagens = roteador._montar_mensagens("Você pode me ouvir?", None)
    sys_prompt = mensagens[0]["content"]

    assert "texto produzido por reconhecimento de fala (STT)" in sys_prompt
    assert "só afirme que o microfone está ativo quando o estado real do sistema confirmar isso" in sys_prompt
    assert "Só declare uma ação concluída quando uma ferramenta retornar sucesso" in sys_prompt
    assert "Não invente dados, fontes, estados do sistema" in sys_prompt
