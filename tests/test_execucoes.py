import asyncio
import os

import pytest

from core.execucoes import RegistroExecucoes
from core.memoria import GerenciadorMemoria
from interface.servidor import ServidorHUD


def test_execucao_persiste_estado_relatorio_apaga_e_redige_segredos(tmp_path):
    registro = RegistroExecucoes(tmp_path / "execucoes.db")
    execucao = registro.iniciar("texto", "config api_key=sk-1234567890abcdefghijkl", "req-1")
    assert os.stat(registro.caminho).st_mode & 0o777 == 0o600
    assert registro.finalizar(execucao, "concluida", "Bearer abcdef1234567890 e resposta")
    item = registro.obter(execucao)
    assert item["estado"] == "concluida"
    assert item["solicitacao"].endswith("[REDACTED]")
    assert "abc" not in registro.relatorio(execucao)
    assert registro.finalizar(execucao, "falhou") is False
    assert registro.excluir(execucao)
    assert registro.obter(execucao) is None


def test_execucao_rejeita_estado_desconhecido(tmp_path):
    registro = RegistroExecucoes(tmp_path / "execucoes.db")
    execucao = registro.iniciar("texto", "oi")
    with pytest.raises(ValueError, match="Estado"):
        registro.finalizar(execucao, "sucesso")


def test_reinicializacao_marca_execucao_abandonada_sem_reexecutar(tmp_path):
    caminho = tmp_path / "execucoes.db"
    primeira = RegistroExecucoes(caminho)
    execucao = primeira.iniciar("texto", "solicitação pendente")

    segunda = RegistroExecucoes(caminho)

    item = segunda.obter(execucao)
    assert item["estado"] == "interrompida"
    assert "não houve retomada automática" in item["erro"]
    assert item["finalizada_em"]
    assert segunda.recuperar_interrompidas() == 0


def test_chat_registra_execucao_com_resposta_correlacionada(tmp_path, monkeypatch):
    import interface.servidor as modulo_servidor
    from core.execucoes import registro_execucoes

    registro = RegistroExecucoes(tmp_path / "execucoes.db")
    monkeypatch.setattr("core.execucoes.registro_execucoes", registro)
    memoria = GerenciadorMemoria(tmp_path / "memoria.db")

    class Cerebro:
        sintetizador = None
        def processar_texto(self, texto, canal="", contexto_conversa=None):
            return f"Resposta para {texto}"

    class LoopTeste:
        async def run_in_executor(self, _executor, funcao, *args):
            return funcao(*args)

    monkeypatch.setattr(modulo_servidor.asyncio, "get_running_loop", lambda: LoopTeste())
    servidor = ServidorHUD(cerebro=Cerebro(), gerenciador_memoria=memoria)

    asyncio.run(servidor._tratar_mensagem_cliente(
        {"tipo": "texto", "dados": "olá", "request_id": "req-correlacionada"}, None
    ))
    execucoes = registro.listar()
    assert len(execucoes) == 1
    assert execucoes[0]["estado"] == "concluida"
    assert registro.obter(execucoes[0]["id"])["resposta"] == "Resposta para olá"
    assert "RELATÓRIO DE EXECUÇÃO" in registro.relatorio(execucoes[0]["id"])


def test_api_oferece_relatorio_exportavel_e_remocao(tmp_path, monkeypatch):
    import core.execucoes as modulo
    registro = RegistroExecucoes(tmp_path / "execucoes.db")
    monkeypatch.setattr(modulo, "registro_execucoes", registro)
    execucao = registro.iniciar("texto", "Consulta")
    registro.finalizar(execucao, "concluida", "Resultado verificável")
    servidor = ServidorHUD()
    rotas = {(rota.path, tuple(sorted(rota.methods or []))): rota.endpoint for rota in servidor.app.routes if hasattr(rota, "methods")}

    async def executar():
        itens = await rotas[("/api/execucoes", ("GET",))](limite=10)
        assert itens[0]["id"] == execucao
        relatorio = await rotas[("/api/execucoes/{execucao_id}/relatorio", ("GET",))](execucao)
        assert "Resultado verificável" in relatorio["relatorio"]
        assert await rotas[("/api/execucoes/{execucao_id}", ("DELETE",))](execucao) == {"sucesso": True}

    asyncio.run(executar())
