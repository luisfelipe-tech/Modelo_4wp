"""
tests/test_sessao_voz.py - Testes da sessão de voz, ativação, cumprimentos,
modo conversa e autenticação integrada.
"""
from pathlib import Path
import sys
import threading
import time
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

from autenticacao_voz import ResultadoAuth
from core.cerebro import JarvisCerebro
from voz.sessao import SessaoVoz
from core.eventos import BarramentoEventos
from voz.stt import TranscritorVoz
from voz.wake_word import DetectorWakeWord


import pytest as _pytest


@_pytest.fixture(autouse=True)
def _sem_audio_real(monkeypatch):
    """Impede que qualquer teste de sessão toque o PortAudio real."""
    import sys as _sys
    from types import SimpleNamespace as _NS
    from unittest.mock import MagicMock as _MM
    monkeypatch.setitem(_sys.modules, "sounddevice", _NS(
        stop=_MM(), play=_MM(), wait=_MM(),
        InputStream=_MM(), OutputStream=_MM(),
    ))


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


def test_inicia_em_espera_de_wake_word_para_reduzir_consumo():
    sessao = SessaoVoz(sintetizador=MagicMock(), autenticador=MagicMock())
    assert sessao.em_modo_conversa is False
    assert sessao.estado == "ouvindo"


def test_parar_interrompe_audio_e_aguarda_thread_de_escuta():
    encerramento = threading.Event()
    sintetizador = MagicMock()
    sintetizador.esta_tocando = True
    sintetizador.interromper.side_effect = lambda **_kwargs: encerramento.set()
    sessao = SessaoVoz(sintetizador=sintetizador, autenticador=MagicMock())
    sessao._rodando = True
    sessao._thread_escuta = threading.Thread(target=encerramento.wait)
    sessao._thread_escuta.start()

    sessao.parar()

    sintetizador.interromper.assert_called_once_with(forcar=True)
    assert sessao._rodando is False
    assert sessao._thread_escuta is None


def test_parar_sem_reproducao_nao_chama_backend_de_audio():
    sintetizador = MagicMock()
    sintetizador.esta_tocando = False
    sessao = SessaoVoz(sintetizador=sintetizador, autenticador=MagicMock())

    sessao.parar()

    sintetizador.interromper.assert_not_called()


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


def test_latencias_da_fala_publicam_evento_com_etapas_mensuradas(monkeypatch):
    bus = BarramentoEventos()
    eventos = []
    bus.inscrever(lambda tipo, dados: eventos.append((tipo, dados)))
    monkeypatch.setattr("voz.sessao.barramento", bus)

    cerebro = MagicMock()
    cerebro.processar_texto.return_value = "Resposta pronta."
    sintetizador = MagicMock()
    sintetizador.tocador = SimpleNamespace(ultimo_inicio_reproducao=None)
    sintetizador.falar_dinamico.side_effect = lambda *_a, **_kw: setattr(
        sintetizador.tocador, "ultimo_inicio_reproducao", time.perf_counter()
    )
    autenticador = MagicMock()
    autenticador.existe_perfil.return_value = False
    transcritor = TranscritorVoz(transcritor_custom=lambda _audio: "teste de latência")
    sessao = SessaoVoz(
        cerebro=cerebro,
        sintetizador=sintetizador,
        transcritor=transcritor,
        autenticador=autenticador,
        detector=MagicMock(),
    )
    sessao._fim_fala_perf_counter = time.perf_counter() - 0.05

    sessao.processar_fala_usuario(np.ones(1600, dtype=np.float32) * 0.1)

    dados = [dados for tipo, dados in eventos if tipo == "latencia"]
    assert len(dados) == 1
    tempos = dados[0]
    assert tempos["fim_fala_ate_transcricao_ms"] > 0
    assert tempos["transcricao_ms"] >= 0
    assert tempos["transcricao_ate_resposta_ms"] >= 0
    assert tempos["cerebro_ms"] >= 0
    assert tempos["resposta_ate_inicio_tts_ms"] >= 0
    assert tempos["fim_fala_ate_inicio_tts_ms"] > 0


def test_fim_da_fala_e_marcado_apos_silencio_confirmado(monkeypatch):
    blocos = iter([
        np.full(1600, 0.1, dtype=np.float32),
        np.zeros(1600, dtype=np.float32),
        np.zeros(1600, dtype=np.float32),
    ])
    fluxo = MagicMock()
    fluxo.__enter__.return_value.read.side_effect = lambda _n: (next(blocos)[:, None], None)
    sounddevice_mock = SimpleNamespace(InputStream=MagicMock(return_value=fluxo))
    monkeypatch.setitem(sys.modules, "sounddevice", sounddevice_mock)
    sessao = SessaoVoz(sintetizador=MagicMock(), autenticador=MagicMock())

    audio = sessao._ouvir_ate_silencio(max_s=1.0, silencio_s=0.2, espera_inicio_s=0.1, limiar=0.01)

    assert len(audio) > 0
    assert sessao._fim_fala_perf_counter is not None


def test_interrupcao_de_tts_por_voz_publica_evento_e_retorna_a_escuta(monkeypatch):
    bus = BarramentoEventos()
    eventos = []
    bus.inscrever(lambda tipo, dados: eventos.append((tipo, dados)))
    monkeypatch.setattr("voz.sessao.barramento", bus)
    sintetizador = MagicMock()
    sintetizador.interromper.return_value = True
    sessao = SessaoVoz(sintetizador=sintetizador, autenticador=MagicMock())

    assert sessao._interromper_fala_por_entrada("voz_detectada") is True

    assert sessao.estado == "ouvindo"
    assert ("interrompido", {"origem": "microfone", "motivo": "voz_detectada", "fala": True}) in eventos


def test_voz_detectada_durante_tts_interrompe_no_fluxo_de_captura(monkeypatch):
    bus = BarramentoEventos()
    eventos = []
    bus.inscrever(lambda tipo, dados: eventos.append((tipo, dados)))
    monkeypatch.setattr("voz.sessao.barramento", bus)
    sintetizador = MagicMock()
    sintetizador.esta_tocando = True
    sintetizador.interromper.side_effect = lambda: setattr(sintetizador, "esta_tocando", False) or True
    blocos = iter([
        np.full(1600, 0.1, dtype=np.float32),
        np.zeros(1600, dtype=np.float32),
        np.zeros(1600, dtype=np.float32),
    ])
    fluxo = MagicMock()
    fluxo.__enter__.return_value.read.side_effect = lambda _n: (next(blocos)[:, None], None)
    monkeypatch.setitem(sys.modules, "sounddevice", SimpleNamespace(InputStream=MagicMock(return_value=fluxo)))
    sessao = SessaoVoz(sintetizador=sintetizador, autenticador=MagicMock())

    sessao._ouvir_ate_silencio(max_s=1.0, silencio_s=0.2, espera_inicio_s=0.1, limiar=0.01)

    sintetizador.interromper.assert_called_once()
    assert sessao.estado == "ouvindo"
    assert any(tipo == "interrompido" for tipo, _ in eventos)


def test_resposta_cancelada_durante_o_cerebro_nao_e_falada():
    class CerebroCancelavel:
        def __init__(self):
            self.atual = None

        def iniciar_requisicao(self):
            if self.atual is not None and not self.atual.is_set():
                self.atual.set()
                anterior_cancelada = True
            else:
                anterior_cancelada = False
            self.atual = threading.Event()
            return self.atual, anterior_cancelada

        def finalizar_requisicao(self, token):
            if self.atual is token:
                self.atual = None

        def obter_tratamento(self):
            return "senhor"

        def processar_texto(self, _texto, **kwargs):
            kwargs["cancelamento"].set()  # outra entrada invalida esta chamada
            return "resposta antiga"

    cerebro = CerebroCancelavel()
    sintetizador = MagicMock()
    autenticador = MagicMock()
    autenticador.existe_perfil.return_value = False
    sessao = SessaoVoz(
        cerebro=cerebro,
        sintetizador=sintetizador,
        autenticador=autenticador,
        transcritor=TranscritorVoz(transcritor_custom=lambda _audio: "consulta"),
        detector=MagicMock(),
    )

    resposta = sessao.processar_fala_usuario(
        np.zeros(1600, dtype=np.float32), texto_previamente_transcrito="consulta"
    )

    assert resposta == ""
    sintetizador.falar_dinamico.assert_not_called()


def test_estado_ouvindo_exige_captura_de_microfone_ativa(monkeypatch):
    bus = BarramentoEventos()
    eventos = []
    bus.inscrever(lambda tipo, dados: eventos.append((tipo, dados)))
    monkeypatch.setattr("voz.sessao.barramento", bus)
    sessao = SessaoVoz(sintetizador=MagicMock(), autenticador=MagicMock())

    sessao.definir_estado("ouvindo")
    assert eventos[-1] == ("estado", "espera")

    sessao._captura_microfone_ativa = True
    sessao._publicar_estado_captura()
    assert eventos[-1] == ("estado", "ouvindo")


def test_estado_falando_exige_inicio_real_de_reproducao(monkeypatch):
    bus = BarramentoEventos()
    eventos = []
    reproduzindo = {"iniciado": False}
    bus.inscrever(lambda tipo, dados: eventos.append((tipo, dados, reproduzindo["iniciado"])))
    monkeypatch.setattr("voz.sessao.barramento", bus)
    cerebro = MagicMock()
    cerebro.processar_texto.return_value = "Resposta real de teste."
    sintetizador = MagicMock()
    sintetizador.tocador = SimpleNamespace(ultimo_inicio_reproducao=None)

    def iniciar_reproducao(*_args, **_kwargs):
        reproduzindo["iniciado"] = True
        sintetizador.tocador.ultimo_inicio_reproducao = time.perf_counter()

    sintetizador.falar_dinamico.side_effect = iniciar_reproducao
    autenticador = MagicMock()
    autenticador.existe_perfil.return_value = False
    sessao = SessaoVoz(
        cerebro=cerebro,
        sintetizador=sintetizador,
        autenticador=autenticador,
        transcritor=TranscritorVoz(transcritor_custom=lambda _audio: "teste"),
    )

    sessao.processar_fala_usuario(
        np.ones(1600, dtype=np.float32) * 0.1,
        texto_previamente_transcrito="teste",
    )

    assert any(tipo == "estado" and dados == "falando" and ativo for tipo, dados, ativo in eventos)


def test_voz_hud_voz_usa_tokens_novos_e_fala_todas_as_respostas(monkeypatch):
    import asyncio
    import interface.servidor as modulo_servidor
    from interface.servidor import ServidorHUD

    class CerebroFalso:
        def __init__(self, sintetizador):
            self.sintetizador = sintetizador
            self.atual = None
            self.chamadas = []

        def iniciar_requisicao(self):
            cancelada = self.atual is not None and not self.atual.is_set()
            if cancelada:
                self.atual.set()
            self.atual = threading.Event()
            return self.atual, cancelada

        def finalizar_requisicao(self, token):
            if self.atual is token:
                self.atual = None

        def obter_tratamento(self):
            return "senhor"

        def processar_texto(self, texto, canal="texto", usuario="Felipe", cancelamento=None):
            self.chamadas.append((texto, canal, cancelamento))
            return f"Resposta {len(self.chamadas)}"

    class MemoriaFalsa:
        def __init__(self):
            self.mensagens = []

        def listar_conversas(self, limite=1):
            return [{"id": 7, "titulo": "Teste"}]

        def obter_mensagens(self, *_args, **_kwargs):
            return []

        def adicionar_mensagem(self, conversa_id, papel, texto):
            self.mensagens.append((conversa_id, papel, texto))

    sintetizador = MagicMock()
    sintetizador.esta_tocando = False
    sintetizador.interromper.return_value = False
    sintetizador.tocador = SimpleNamespace(ultimo_inicio_reproducao=None)
    falas = []

    def falar(texto, **_kwargs):
        falas.append(texto)
        sintetizador.tocador.ultimo_inicio_reproducao = time.perf_counter()

    sintetizador.falar_dinamico.side_effect = falar
    cerebro = CerebroFalso(sintetizador)
    autenticador = MagicMock()
    autenticador.existe_perfil.return_value = False
    sessao = SessaoVoz(
        cerebro=cerebro,
        sintetizador=sintetizador,
        autenticador=autenticador,
        transcritor=MagicMock(),
        detector=MagicMock(),
    )
    bus = BarramentoEventos()
    eventos = []
    bus.inscrever(lambda tipo, dados: eventos.append((tipo, dados)))
    monkeypatch.setattr("voz.sessao.barramento", bus)
    monkeypatch.setattr(modulo_servidor, "barramento", bus)
    servidor = ServidorHUD(cerebro=cerebro, gerenciador_memoria=MemoriaFalsa())

    async def processar_no_cerebro(texto, canal, cancelamento=None, contexto_conversa=None):
        return cerebro.processar_texto(texto, canal=canal, cancelamento=cancelamento)

    monkeypatch.setattr(servidor, "_processar_no_cerebro", processar_no_cerebro)

    class ThreadImediata:
        def __init__(self, target, daemon=True):
            self.target = target

        def start(self):
            self.target()

    monkeypatch.setattr(modulo_servidor.threading, "Thread", ThreadImediata)

    sessao.processar_fala_usuario(
        np.ones(1600, dtype=np.float32) * 0.1,
        texto_previamente_transcrito="primeira fala",
    )
    asyncio.run(servidor._tratar_mensagem_cliente(
        {"tipo": "texto", "dados": "mensagem digitada"}, None
    ))
    sessao.processar_fala_usuario(
        np.ones(1600, dtype=np.float32) * 0.1,
        texto_previamente_transcrito="segunda fala",
    )

    assert [c[0] for c in cerebro.chamadas] == [
        "primeira fala", "mensagem digitada", "segunda fala"
    ]
    assert [fala for fala in falas] == ["Resposta 1", "Resposta 2", "Resposta 3"]
    assert cerebro.atual is None
    mensagens_voz = [
        dados for tipo, dados in eventos
        if tipo == "mensagem" and isinstance(dados, dict)
        and dados.get("origem") == "usuario" and dados.get("canal") == "voz"
    ]
    assert len(mensagens_voz) == 2


def test_modo_continuo_volta_a_capturar_sem_timeout(monkeypatch):
    cerebro = SimpleNamespace(
        obter_tratamento=lambda: "senhor",
        processar_texto=lambda *_args, **_kwargs: "Resposta",
    )
    sessao = SessaoVoz(
        cerebro=cerebro,
        sintetizador=MagicMock(),
        autenticador=MagicMock(),
        transcritor=MagicMock(),
        detector=MagicMock(),
    )
    sessao.em_modo_conversa = True
    sessao.estado = "em conversa"
    sessao._rodando = True
    chamadas_captura = []
    audio_fala = np.ones(1600, dtype=np.float32) * 0.1

    def capturar(**kwargs):
        chamadas_captura.append(kwargs)
        if len(chamadas_captura) == 6:
            sessao._rodando = False
            return np.zeros(0, dtype=np.float32)
        return audio_fala

    processar = MagicMock(return_value="Resposta falada")
    monkeypatch.setattr(sessao, "_ouvir_ate_silencio", capturar)
    monkeypatch.setattr(sessao, "processar_fala_usuario", processar)

    sessao.iniciar_loop()

    assert processar.call_count == 5
    assert len(chamadas_captura) == 6
    assert chamadas_captura[0]["max_s"] == float("inf")
    assert sessao.em_modo_conversa is True


def test_desligar_conversa_descarta_captura_parcial(monkeypatch):
    cerebro = SimpleNamespace(obter_tratamento=lambda: "senhor")
    sessao = SessaoVoz(cerebro=cerebro, sintetizador=MagicMock(), autenticador=MagicMock())
    sessao.em_modo_conversa = True
    sessao._ouvir_ate_silencio = MagicMock(
        side_effect=lambda **_kwargs: setattr(sessao, "em_modo_conversa", False)
        or np.ones(1600, dtype=np.float32)
    )
    sessao.processar_fala_usuario = MagicMock()

    sessao._executar_ciclo_escuta()

    sessao.processar_fala_usuario.assert_not_called()


def test_ativacao_comum_tambem_inicia_modo_conversa_continuo():
    cerebro = SimpleNamespace(
        obter_tratamento=lambda: "senhor",
        processar_texto=lambda *_args, **_kwargs: "Resposta",
    )
    sintetizador = MagicMock()
    cfg = MagicMock()
    cfg.obter_interface.return_value = {"abrir_ao_ativar": False}
    cfg.obter_modo.return_value = {"intervalo_reabertura_h": 3}
    sessao = SessaoVoz(
        cerebro=cerebro,
        config_mgr=cfg,
        sintetizador=sintetizador,
        autenticador=MagicMock(),
        transcritor=MagicMock(),
        detector=MagicMock(),
        relogio=lambda: 1001.0,
    )
    sessao.ultima_sessao_ts = 1000.0

    sessao.lidar_com_ativacao_wake_word()

    sintetizador.falar_sim_senhor_instantaneo.assert_called_once_with(bloqueante=True)
    assert sessao.em_modo_conversa is True


def test_excecao_no_tts_limpa_flag_e_captura_volta(monkeypatch):
    sintetizador = MagicMock()
    sintetizador.esta_tocando = False
    sintetizador.falar_dinamico.side_effect = RuntimeError("tts falhou")
    cerebro = SimpleNamespace(obter_tratamento=lambda: "senhor", processar_texto=lambda *_a, **_k: "resposta")
    transcritor = TranscritorVoz(transcritor_custom=lambda _audio: "comando")
    sessao = SessaoVoz(cerebro=cerebro, sintetizador=sintetizador, transcritor=transcritor,
                       autenticador=MagicMock(existe_perfil=MagicMock(return_value=False)))

    with pytest.raises(RuntimeError):
        sessao.processar_fala_usuario(np.ones(1600, dtype=np.float32), texto_previamente_transcrito="comando")
    assert sessao._tts_da_sessao_ativo is False

    blocos = iter([np.full(1600, 0.1, dtype=np.float32), np.zeros(1600, dtype=np.float32)])
    fluxo = MagicMock()
    fluxo.__enter__.return_value.read.side_effect = lambda _n: (next(blocos)[:, None], None)
    monkeypatch.setitem(sys.modules, "sounddevice", SimpleNamespace(InputStream=MagicMock(return_value=fluxo)))
    assert len(sessao._ouvir_ate_silencio(max_s=1, silencio_s=0.1, espera_inicio_s=0.1, limiar=0.01)) > 0


def test_interrupcao_permite_entregar_proxima_fala_ao_stt(monkeypatch):
    sintetizador = MagicMock()
    sintetizador.esta_tocando = True
    sintetizador.interromper.side_effect = lambda **_kw: setattr(sintetizador, "esta_tocando", False) or True
    blocos = iter([np.full(1600, 0.1, dtype=np.float32), np.zeros(1600, dtype=np.float32)])
    fluxo = MagicMock()
    fluxo.__enter__.return_value.read.side_effect = lambda _n: (next(blocos)[:, None], None)
    monkeypatch.setitem(sys.modules, "sounddevice", SimpleNamespace(InputStream=MagicMock(return_value=fluxo)))
    stt = MagicMock()
    stt.transcrever.return_value = "próxima fala"
    cerebro = SimpleNamespace(obter_tratamento=lambda: "senhor", processar_texto=lambda *_a, **_k: "ok")
    sessao = SessaoVoz(cerebro=cerebro, sintetizador=sintetizador, transcritor=stt,
                       autenticador=MagicMock(existe_perfil=MagicMock(return_value=False)))
    audio = sessao._ouvir_ate_silencio(max_s=1, silencio_s=0.1, espera_inicio_s=0.1, limiar=0.01)
    sessao.processar_fala_usuario(audio)
    stt.transcrever.assert_called_once()


def test_timeout_tts_limpa_flags_e_retorna(monkeypatch):
    import voz.sessao as modulo_sessao
    monkeypatch.setattr(modulo_sessao, "TEMPO_MAXIMO_TTS_SESSAO_S", 0.01)
    sintetizador = MagicMock()
    sintetizador.esta_tocando = True
    cerebro = SimpleNamespace(obter_tratamento=lambda: "senhor", processar_texto=lambda *_a, **_k: "ok")
    sessao = SessaoVoz(cerebro=cerebro, sintetizador=sintetizador,
                       transcritor=TranscritorVoz(transcritor_custom=lambda _audio: "comando"),
                       autenticador=MagicMock(existe_perfil=MagicMock(return_value=False)))
    sessao.processar_fala_usuario(np.ones(1600, dtype=np.float32), texto_previamente_transcrito="comando")
    sintetizador.interromper.assert_called_once_with(forcar=True)
    assert sessao._tts_da_sessao_ativo is False
