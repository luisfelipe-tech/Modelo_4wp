"""
tests/test_sistema_linux_e_permissoes.py - Testes das ferramentas de sistema Linux e controle de permissões.
"""
from pathlib import Path
import pytest
from core.config_loader import ConfigManager
from ferramentas.sistema_linux import ControlePermissoesLinux, FerramentasLinux


def test_controle_permissoes_caminhos():
    config_mgr = ConfigManager()
    controle = ControlePermissoesLinux(config_mgr)

    # Home e subdiretórios permitidos
    assert controle.caminho_permitido(Path.home()) is True
    assert controle.caminho_permitido(Path.home() / "Documentos") is True

    # Diretório raiz fora da Home não deve ser permitido
    assert controle.caminho_permitido(Path("/etc/shadow")) is False
    assert controle.caminho_permitido(Path("/root")) is False


def test_listar_diretorio_autorizado(tmp_path):
    # Cria estrutura em pasta de teste
    sub = tmp_path / "meus_docs"
    sub.mkdir()
    (sub / "teste.txt").write_text("Ola mundo")

    ferramentas = FerramentasLinux()
    with pytest.MonkeyPatch.context() as m:
        m.setattr(ferramentas.permissoes, "caminho_permitido", lambda p: True)
        m.setattr(ferramentas.permissoes, "resolver_caminho", lambda p: sub)

        sucesso, itens = ferramentas.listar_diretorio(str(sub))
        assert sucesso is True
        assert len(itens) == 1
        assert itens[0]["nome"] == "teste.txt"
        assert itens[0]["tipo"] == "arquivo"


def test_escrever_arquivo_com_backup(tmp_path):
    arquivo = tmp_path / "config_app.txt"
    arquivo.write_text("versao=1")

    ferramentas = FerramentasLinux()
    with pytest.MonkeyPatch.context() as m:
        m.setattr(ferramentas.permissoes, "caminho_permitido", lambda p: True)
        m.setattr(ferramentas.permissoes, "resolver_caminho", lambda p: arquivo)
        m.setattr(ferramentas.permissoes, "nivel_operacao", lambda op: "autorizado")

        sucesso, msg, precisa_conf = ferramentas.escrever_arquivo(str(arquivo), "versao=2")
        assert sucesso is True
        assert precisa_conf is False
        assert arquivo.read_text() == "versao=2"

        # Verifica criação do backup automático .bak
        backup = arquivo.with_suffix(".txt.bak")
        assert backup.exists()
        assert backup.read_text() == "versao=1"


def test_status_hardware():
    ferramentas = FerramentasLinux()
    status = ferramentas.obter_status_hardware()
    assert "cpu_percent" in status
    assert "ram_percent" in status
    assert "disco_percent" in status
    assert isinstance(status["cpu_percent"], (int, float))
    assert isinstance(status["ram_percent"], (int, float))
