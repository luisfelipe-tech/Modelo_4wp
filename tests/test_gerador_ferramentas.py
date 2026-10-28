"""
tests/test_gerador_ferramentas.py - Testes de Nível 3: Geração de ferramentas, Git commit e Rollback.
"""
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from core.cerebro import JarvisCerebro
from core.gerador_ferramentas import GeradorFerramentas


def test_proposta_ferramenta_geracao_e_sintaxe():
    gerador = GeradorFerramentas()
    resposta = gerador.propor_ferramenta("converter moeda de dolar para real")

    assert "Arquivo proposto" in resposta
    assert "converter_moeda_de_dolar_para_real.py" in resposta
    assert "confirmar ferramenta" in resposta
    assert gerador.ferramenta_pendente is not None


def test_ativacao_e_rollback_git(tmp_path):
    gerador = GeradorFerramentas()
    gerador.propor_ferramenta("calcular fatorial de um numero")
    assert gerador.ferramenta_pendente is not None

    with patch("subprocess.run") as mock_subproc:
        mock_subproc.return_value = MagicMock(returncode=0, stdout="feat(ferramenta): adiciona ferramenta")
        
        # Confirmação
        resp_confirma = gerador.confirmar_e_ativar()
        assert "ativada e registrada" in resp_confirma
        assert gerador.ferramenta_pendente is None

        # Rollback
        resp_rollback = gerador.desfazer_ultima_mudanca()
        assert "revertida com sucesso" in resp_rollback


def test_cerebro_integracao_aprender_ferramenta():
    cerebro = JarvisCerebro()
    resp = cerebro.processar_texto("Jarvis, aprenda a limpar cache temporario")
    assert "Arquivo proposto" in resp
    assert "ferramentas_geradas" in resp
