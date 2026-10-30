import json
import sqlite3
import threading
import time
from datetime import datetime, timezone

import pytest

from core.automacoes import GestorAutomacoes


def test_automacoes_validam_intervalos_pausam_e_excluem_historico(tmp_path):
    gestor = GestorAutomacoes(tmp_path / "automacoes.db")
    with pytest.raises(ValueError, match="não permitido"):
        gestor.criar("Comando", "terminal_arbitrario", 60)
    with pytest.raises(ValueError, match="1 minuto"):
        gestor.criar("Muito rápida", "espaco_disco", 10)

    rotina = gestor.criar("Disco", "espaco_disco", 60)
    assert rotina["habilitada"] is True
    pausada = gestor.editar(rotina["id"], habilitada=False)
    assert pausada["habilitada"] is False
    reativada = gestor.editar(rotina["id"], habilitada=True, intervalo_segundos=120)
    assert reativada["intervalo_segundos"] == 120
    assert gestor.excluir(rotina["id"])
    assert gestor.historico(rotina["id"]) == []


def test_verificacao_disco_registra_resultado_real_e_auditoria(tmp_path):
    gestor = GestorAutomacoes(tmp_path / "automacoes.db")
    rotina = gestor.criar("Checar disco", "espaco_disco", 60)
    execucao = gestor.executar(rotina["id"])
    resultado = json.loads(execucao["resultado"])
    assert execucao["estado"] == "concluida"
    assert resultado["caminho"]
    assert resultado["total_bytes"] > 0
    assert 0 <= resultado["livre_percentual"] <= 100
    historico = gestor.historico(rotina["id"])
    assert historico[0]["id"] == execucao["id"]
    assert historico[0]["duracao_ms"] >= 0


def test_verificacoes_de_servico_e_ollama_usam_clientes_restritos(tmp_path, monkeypatch):
    import core.automacoes as modulo
    from types import SimpleNamespace

    gestor = GestorAutomacoes(tmp_path / "automacoes.db")
    monkeypatch.setattr(modulo.shutil, "which", lambda _nome: "/usr/bin/systemctl")
    monkeypatch.setattr(modulo.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout="active\n", stderr="", returncode=0))
    estado = json.loads(gestor._executar_verificacao("servico_jarvis"))
    assert estado["estado"] == "active"

    class RespostaLocal:
        def __enter__(self): return self
        def __exit__(self, *_args): return False
        def read(self, _limite): return b'{"models":[{"name":"qwen3:1.7b"}]}'
    monkeypatch.setattr(modulo.urllib.request, "urlopen", lambda _req, timeout: RespostaLocal())
    ollama = json.loads(gestor._executar_verificacao("ollama_local"))
    assert ollama == {"conectado": True, "modelos": ["qwen3:1.7b"]}


def test_agendador_executa_rotina_vencida_em_background(tmp_path):
    gestor = GestorAutomacoes(tmp_path / "automacoes.db", intervalo_poll=0.05)
    rotina = gestor.criar("Disco agendado", "espaco_disco", 60)
    with sqlite3.connect(gestor.caminho) as conn:
        conn.execute("UPDATE automacoes SET proxima_execucao=? WHERE id=?",
                     (datetime.now(timezone.utc).replace(year=2000).isoformat(), rotina["id"]))
    terminou = threading.Event()

    def verificar(_tipo):
        terminou.set()
        return '{"verificado":true}'

    gestor._executar_verificacao = verificar
    gestor.iniciar_agendador()
    try:
        assert terminou.wait(2.5)
        prazo = time.monotonic() + 1.0
        while not gestor.historico(rotina["id"]) and time.monotonic() < prazo:
            time.sleep(0.01)
        assert gestor.historico(rotina["id"])[0]["estado"] == "concluida"
    finally:
        gestor.parar_agendador()


def test_api_crud_e_execucao_manual_com_historico(tmp_path, monkeypatch):
    import asyncio
    import core.automacoes as modulo
    from interface.servidor import ServidorHUD

    gestor = GestorAutomacoes(tmp_path / "automacoes.db")
    monkeypatch.setattr(modulo, "gestor_automacoes", gestor)
    servidor = ServidorHUD()
    rotas = {(rota.path, tuple(sorted(rota.methods or []))): rota.endpoint for rota in servidor.app.routes if hasattr(rota, "methods")}

    async def executar():
        criada = await rotas[("/api/automacoes", ("POST",))](
            {"nome": "Disco", "tipo": "espaco_disco", "intervalo_segundos": 120, "habilitada": True}
        )
        assert criada["habilitada"] is True
        pausada = await rotas[("/api/automacoes/{automacao_id}", ("PUT",))](
            criada["id"], {"habilitada": False}
        )
        assert pausada["habilitada"] is False
        execucao = await rotas[("/api/automacoes/{automacao_id}/executar", ("POST",))](criada["id"])
        historico = await rotas[("/api/automacoes/{automacao_id}/historico", ("GET",))](criada["id"], limite=10)
        assert historico[0]["id"] == execucao["id"]
        assert await rotas[("/api/automacoes/{automacao_id}", ("DELETE",))](criada["id"]) == {"sucesso": True}

    asyncio.run(executar())
