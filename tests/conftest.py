"""
tests/conftest.py - Isola os testes da configuração real.

Antes, testes como "modo consultivo sempre" gravavam direto em config/modo.yaml e deixavam o
Jarvis em modo consultivo (a encenação de Plano/Opções) depois de rodar a suíte. Agora cada teste
trabalha numa cópia temporária de config/ e de logs/ (auditoria e histórico de tempos).
"""
import shutil
from pathlib import Path

import pytest

CONFIG_REAL = Path(__file__).resolve().parent.parent / "config"


@pytest.fixture(autouse=True)
def config_isolada(tmp_path, monkeypatch):
    copia = tmp_path / "config"
    shutil.copytree(CONFIG_REAL, copia)
    monkeypatch.setattr("core.config_loader.CONFIG_DIR", copia)
    return copia


@pytest.fixture(autouse=True)
def logs_isolados(tmp_path, monkeypatch):
    logs = tmp_path / "logs"
    logs.mkdir()
    monkeypatch.setattr("core.auditoria.LOGS_DIR", logs)
    monkeypatch.setattr("core.auditoria.auditoria.log_path", logs / "auditoria.log")
    monkeypatch.setattr("core.estimativa_tempo.LOGS_DIR", logs)
    return logs
