"""
tests/test_personalizacao.py - Testes de Personalização por Voz (Nível 1 Regras, Nível 2 Macros e Tratamento).
"""
import pytest

from core.cerebro import JarvisCerebro
from core.config_loader import ConfigManager
from core.personalizacao import GerenciadorPersonalizacao


def test_nivel_1_regras_salvar_e_listar(tmp_path):
    cfg_mgr = ConfigManager(config_dir=tmp_path / "config")
    p = GerenciadorPersonalizacao(config_mgr=cfg_mgr)

    resp_salvar = p.salvar_regra("Nunca use termos em inglês sem tradução")
    assert "registrada" in resp_salvar.lower()

    lista = p.listar_regras()
    assert "Nunca use termos em inglês" in lista


def test_nivel_1_regras_remover(tmp_path):
    cfg_mgr = ConfigManager(config_dir=tmp_path / "config")
    p = GerenciadorPersonalizacao(config_mgr=cfg_mgr)

    p.salvar_regra("Regra temporária de teste")
    resp_rem = p.remover_regra("temporária")
    assert "desativada" in resp_rem.lower()


def test_nivel_2_macros_criar_e_obter(tmp_path):
    cfg_mgr = ConfigManager(config_dir=tmp_path / "config")
    p = GerenciadorPersonalizacao(config_mgr=cfg_mgr)

    resp = p.criar_macro("modo foco", ["volume em 25%", "abrir youtube"])
    assert "configurada com 2 comandos" in resp

    comandos = p.obter_comandos_macro("executar modo foco")
    assert comandos == ["volume em 25%", "abrir youtube"]


def test_alteracao_tratamento_dinamico(tmp_path):
    cfg_mgr = ConfigManager(config_dir=tmp_path / "config")
    p = GerenciadorPersonalizacao(config_mgr=cfg_mgr)

    resp = p.alterar_tratamento("chefe")
    assert "chefe" in resp
    assert p.obter_tratamento() == "chefe"


def test_cerebro_execucao_macro_completa(tmp_path):
    cfg_mgr = ConfigManager(config_dir=tmp_path / "config")
    cerebro = JarvisCerebro(config_mgr=cfg_mgr)

    # Criação da macro via chat
    cerebro.processar_texto("Jarvis, cria o comando 'trabalho': volume em 40%, silenciar")
    
    # Execução da macro
    resp_exec = cerebro.processar_texto("executar trabalho")
    assert "Macro executada" in resp_exec
    assert "40%" in resp_exec
    assert "silenciado" in resp_exec
