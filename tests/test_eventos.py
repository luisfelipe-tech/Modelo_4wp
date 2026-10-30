"""
tests/test_eventos.py - Testes unitários do barramento de eventos pub/sub e segurança.
"""
import pytest

from core.eventos import BarramentoEventos


def test_barramento_pub_sub():
    bus = BarramentoEventos()
    recebidos = []

    desinscrever = bus.inscrever(lambda tipo, dados: recebidos.append((tipo, dados)))
    bus.publicar("estado", "ouvindo")
    bus.publicar("nivel_voz_usuario", 0.45)

    assert len(recebidos) == 2
    assert recebidos[0] == ("estado", "ouvindo")
    assert recebidos[1] == ("nivel_voz_usuario", 0.45)

    desinscrever()
    bus.publicar("estado", "falando")
    # Não deve ter recebido após desinscrição
    assert len(recebidos) == 2


def test_barramento_sanitizacao_seguranca():
    bus = BarramentoEventos()
    recebidos = []

    bus.inscrever(lambda tipo, dados: recebidos.append((tipo, dados)))

    # Tentativa de publicar payload com campos de senha
    payload = {"usuario": "Felipe", "senha": "secret123", "hash": "abc456", "acao": "login"}
    bus.publicar("autenticacao", payload)

    assert len(recebidos) == 1
    _, dados = recebidos[0]
    assert dados["senha"] == "[PROTEGIDO]"
    assert dados["hash"] == "[PROTEGIDO]"
    assert dados["usuario"] == "Felipe"


def test_barramento_snapshot():
    bus = BarramentoEventos()
    bus.publicar("estado", "pensando")
    snapshot = bus.obter_snapshot()
    assert snapshot["estado"] == "pensando"


def test_snapshot_nao_inventa_modelo_ou_metricas_do_sistema():
    snapshot = BarramentoEventos().obter_snapshot()
    assert snapshot["modelo_em_uso"]["provedor"] == "não consultado"
    assert snapshot["modelo_em_uso"]["modelo"] == "aguardando primeira requisição"
    assert snapshot["sistema"] is None


def test_barramento_publica_medidas_de_latencia():
    bus = BarramentoEventos()
    recebidos = []
    bus.inscrever(lambda tipo, dados: recebidos.append((tipo, dados)))
    latencias = {"transcricao_ms": 12.3, "cerebro_ms": 45.6}

    bus.publicar("latencia", latencias)

    assert recebidos == [("latencia", latencias)]


def test_barramento_publica_evento_de_interrupcao():
    bus = BarramentoEventos()
    recebidos = []
    bus.inscrever(lambda tipo, dados: recebidos.append((tipo, dados)))

    bus.publicar("interrompido", {"origem": "hud", "requisicao": True, "fala": True})

    assert recebidos == [("interrompido", {"origem": "hud", "requisicao": True, "fala": True})]
