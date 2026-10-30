"""
tests/test_agente_modos.py - Testes dos Modos Direto e Consultivo, Agente e Segurança.
"""
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from core.agente import AgenteExecucao
from core.classificador_modo import ClassificadorModo
from core.estimativa_tempo import EstimadorTempo
from core.seguranca import comando_terminal_eh_critico, eh_acao_protegida
from ferramentas.basicas import FerramentasBasicas


def test_seguranca_acoes_protegidas():
    assert eh_acao_protegida("apagar_arquivo") is True
    assert eh_acao_protegida("sudo") is True
    assert eh_acao_protegida("desligar") is True
    assert eh_acao_protegida("tocar_musica") is False

    assert comando_terminal_eh_critico("rm -rf /tmp/teste") is True
    assert comando_terminal_eh_critico("sudo apt install vim") is True
    assert comando_terminal_eh_critico("ls -la") is False


def test_classificador_modo_override():
    classificador = ClassificadorModo()

    # Sobrescrita por voz
    res, msg = classificador.processar_comando_configuracao("Jarvis, modo consultivo sempre")
    assert res == "consultivo"
    assert classificador.classificar("qualquer tarefa simples") == "consultivo"

    res, msg = classificador.processar_comando_configuracao("execute direto sem perguntar")
    assert res == "direto"
    assert classificador.classificar("crie um script complexo de backup") == "direto"

    res, msg = classificador.processar_comando_configuracao("volte ao automatico")
    assert res == "auto"
    assert classificador.classificar("horas") == "direto"
    assert classificador.classificar("crie um script de backup dos arquivos") == "consultivo"


def test_especificacao_grande_de_software_no_modo_automatico_vai_direto():
    classificador = ClassificadorModo()
    pedido = "Desenvolva um sistema de software com estes requisitos detalhados: " + "implementar cada requisito com cuidado. " * 25
    assert classificador.classificar(pedido) == "direto"


def test_fluxo_modo_consultivo_aguarda_confirmacao():
    classificador = ClassificadorModo()
    classificador.processar_comando_configuracao("modo consultivo sempre")

    agente = AgenteExecucao(classificador_modo=classificador)

    # Passo 1: Usuário pede tarefa complexa -> Agente apresenta plano e para
    resposta = agente.executar("organize meus arquivos da pasta downloads")
    assert "Plano de Execução" in resposta
    assert "Opção 1 (Recomendada)" in resposta
    assert agente.plano_pendente is not None  # Nada executado ainda!

    # Passo 2: Usuário escolhe a opção recomendada
    resp_exec = agente.executar("a recomendada")
    assert "Execução não confirmada" in resp_exec
    assert "não executei" in resp_exec.lower()
    assert agente.plano_pendente is None


def test_modo_consultivo_cancelamento():
    classificador = ClassificadorModo()
    classificador.processar_comando_configuracao("modo consultivo sempre")
    agente = AgenteExecucao(classificador_modo=classificador)

    agente.executar("refatore o codigo do sistema")
    assert agente.plano_pendente is not None

    # Cancelar
    res_cancela = agente.executar("cancela tudo")
    assert "cancelada" in res_cancela.lower()
    assert agente.plano_pendente is None


def test_ferramentas_basicas_lembretes_e_hora(tmp_path, monkeypatch):
    import ferramentas.basicas as fb
    arq_tmp = tmp_path / "lembretes_teste.json"
    monkeypatch.setenv("JARVIS_LEMBRETES_PATH", str(arq_tmp))
    monkeypatch.setattr(fb, "LEMBRETES_FILE", arq_tmp)

    prod_path = fb.CONFIG_DIR / "lembretes.json"
    conteudo_antes = prod_path.read_text(encoding="utf-8") if prod_path.exists() else None

    msg_hora = fb.FerramentasBasicas.data_e_hora()
    assert "Hoje é" in msg_hora

    msg_salvo = fb.FerramentasBasicas.salvar_lembrete("Comprar café para o laboratório isolado")
    assert "salvo" in msg_salvo.lower()

    lista = fb.FerramentasBasicas.listar_lembretes()
    assert "Comprar café para o laboratório isolado" in lista

    # Arquivo temporário gravado com sucesso
    assert arq_tmp.exists()
    assert "Comprar café para o laboratório isolado" in arq_tmp.read_text(encoding="utf-8")

    # Arquivo de produção permaneceu absolutamente inalterado
    if prod_path.exists():
        conteudo_depois = prod_path.read_text(encoding="utf-8")
        assert conteudo_depois == conteudo_antes
        assert "Comprar café para o laboratório isolado" not in conteudo_depois
