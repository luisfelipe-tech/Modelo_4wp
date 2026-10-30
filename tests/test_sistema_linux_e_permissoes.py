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

        sucesso, msg, precisa_conf = ferramentas.escrever_arquivo(
            str(arquivo), "versao=2", confirmar_substituicao=True
        )
        assert sucesso is True
        assert precisa_conf is False
        assert arquivo.read_text() == "versao=2"

        # Verifica criação do backup automático .bak
        backup = arquivo.with_suffix(".txt.bak")
        assert backup.exists()
        assert backup.read_text() == "versao=1"


def test_escrever_arquivo_preserva_backup_anterior(tmp_path):
    arquivo = tmp_path / "config_app.txt"
    arquivo.write_text("versao=2")
    arquivo.with_suffix(".txt.bak").write_text("backup anterior")
    ferramentas = FerramentasLinux()
    with pytest.MonkeyPatch.context() as m:
        m.setattr(ferramentas.permissoes, "caminho_permitido", lambda _p: True)
        m.setattr(ferramentas.permissoes, "resolver_caminho", lambda _p: arquivo)
        m.setattr(ferramentas.permissoes, "nivel_operacao", lambda _op: "autorizado")
        sucesso, _, confirmar = ferramentas.escrever_arquivo(
            str(arquivo), "versao=3", confirmar_substituicao=True
        )
    assert sucesso and not confirmar
    assert arquivo.with_suffix(".txt.bak").read_text() == "backup anterior"
    assert arquivo.with_suffix(".txt.bak.1").read_text() == "versao=2"


def test_escrever_arquivo_exige_confirmacao_em_substituicao_do_agente(tmp_path):
    arquivo = tmp_path / "existente.txt"
    arquivo.write_text("original")
    ferramentas = FerramentasLinux()
    with pytest.MonkeyPatch.context() as m:
        m.setattr(ferramentas.permissoes, "caminho_permitido", lambda _p: True)
        m.setattr(ferramentas.permissoes, "resolver_caminho", lambda _p: arquivo)
        m.setattr(ferramentas.permissoes, "nivel_operacao", lambda _op: "autorizado")
        sucesso, mensagem, confirmar = ferramentas.escrever_arquivo(
            str(arquivo), "novo", confirmar_substituicao=False
        )
    assert not sucesso and confirmar
    assert "confirmação" in mensagem.lower()
    assert arquivo.read_text() == "original"


def test_escrever_arquivo_limita_tamanho_e_bloqueia_credenciais(tmp_path):
    ferramentas = FerramentasLinux()
    destino = tmp_path / "novo.txt"
    with pytest.MonkeyPatch.context() as m:
        m.setattr(ferramentas.permissoes, "caminho_permitido", lambda _p: True)
        m.setattr(ferramentas.permissoes, "resolver_caminho", lambda _p: destino)
        m.setattr(ferramentas.permissoes, "nivel_operacao", lambda _op: "autorizado")
        sucesso, mensagem, _ = ferramentas.escrever_arquivo(str(destino), "x" * 1_000_001)
        assert not sucesso and "1 MB" in mensagem
        destino = tmp_path / ".env"
        m.setattr(ferramentas.permissoes, "resolver_caminho", lambda _p: destino)
        sucesso, mensagem, _ = ferramentas.escrever_arquivo(str(destino), "TOKEN=secreto")
    assert not sucesso and "credenciais" in mensagem.lower()
    assert not destino.exists()


def test_escrever_arquivo_respeita_politica_de_confirmacao(tmp_path):
    arquivo = tmp_path / "novo.txt"
    ferramentas = FerramentasLinux()
    with pytest.MonkeyPatch.context() as m:
        m.setattr(ferramentas.permissoes, "caminho_permitido", lambda _p: True)
        m.setattr(ferramentas.permissoes, "resolver_caminho", lambda _p: arquivo)
        m.setattr(ferramentas.permissoes, "nivel_operacao", lambda _op: "confirmacao")
        sucesso, _, confirmar = ferramentas.escrever_arquivo(str(arquivo), "novo")
    assert not sucesso and confirmar
    assert not arquivo.exists()


def test_escrever_arquivo_novo_tambem_exige_confirmacao_explicita(tmp_path):
    arquivo = tmp_path / "novo.txt"
    ferramentas = FerramentasLinux()
    with pytest.MonkeyPatch.context() as m:
        m.setattr(ferramentas.permissoes, "caminho_permitido", lambda _p: True)
        m.setattr(ferramentas.permissoes, "resolver_caminho", lambda _p: arquivo)
        m.setattr(ferramentas.permissoes, "nivel_operacao", lambda _op: "autorizado")
        sucesso, _, confirmar = ferramentas.escrever_arquivo(str(arquivo), "novo")
        assert not sucesso and confirmar and not arquivo.exists()
        sucesso, _, confirmar = ferramentas.escrever_arquivo(
            str(arquivo), "novo", confirmar_substituicao=True
        )
    assert sucesso and not confirmar and arquivo.read_text() == "novo"


def test_falha_de_disco_nao_substitui_arquivo_existente(tmp_path, monkeypatch):
    arquivo = tmp_path / "config.txt"
    arquivo.write_text("original")
    ferramentas = FerramentasLinux()
    monkeypatch.setattr(ferramentas.permissoes, "caminho_permitido", lambda _p: True)
    monkeypatch.setattr(ferramentas.permissoes, "resolver_caminho", lambda _p: arquivo)
    monkeypatch.setattr(ferramentas.permissoes, "nivel_operacao", lambda _op: "autorizado")
    monkeypatch.setattr("ferramentas.sistema_linux.os.replace", lambda *_a: (_ for _ in ()).throw(OSError("disco cheio")))

    sucesso, mensagem, _ = ferramentas.escrever_arquivo(str(arquivo), "novo", confirmar_substituicao=True)

    assert not sucesso and "OSError" in mensagem
    assert arquivo.read_text() == "original"
    assert arquivo.with_suffix(".txt.bak").read_text() == "original"
    assert not list(tmp_path.glob(".config.txt.*.tmp"))


def test_ler_arquivo_bloqueia_sensivel_e_limita_tamanho(tmp_path):
    ferramentas = FerramentasLinux()
    sensivel = tmp_path / ".env"
    sensivel.write_text("TOKEN=privado")
    normal = tmp_path / "nota.txt"
    normal.write_text("texto")
    with pytest.MonkeyPatch.context() as m:
        m.setattr(ferramentas.permissoes, "caminho_permitido", lambda _p: True)
        m.setattr(ferramentas.permissoes, "resolver_caminho", lambda caminho: Path(caminho))
        ok, _ = ferramentas.ler_arquivo(str(sensivel))
        assert not ok
        ok, conteudo = ferramentas.ler_arquivo(str(normal))
        assert ok and conteudo == "texto"
        ok, mensagem = ferramentas.ler_arquivo(str(normal), max_bytes=2)
        assert not ok and "limite" in mensagem


def test_ler_arquivo_bloqueia_diretorio_de_chaves_e_redige_segredos_em_texto(tmp_path):
    ferramentas = FerramentasLinux()
    gnupg = tmp_path / ".gnupg"
    gnupg.mkdir()
    chave = gnupg / "private.asc"
    chave.write_text("conteúdo reservado")
    texto = tmp_path / "configuracao.txt"
    texto.write_text("api_key=VALOR_DE_TESTE\nBearer TOKEN_DE_TESTE\ntexto público")
    with pytest.MonkeyPatch.context() as m:
        m.setattr(ferramentas.permissoes, "caminho_permitido", lambda _p: True)
        m.setattr(ferramentas.permissoes, "resolver_caminho", lambda caminho: Path(caminho))
        ok, _ = ferramentas.ler_arquivo(str(chave))
        assert not ok
        ok, conteudo = ferramentas.ler_arquivo(str(texto))
        assert ok
        assert "VALOR_DE_TESTE" not in conteudo and "TOKEN_DE_TESTE" not in conteudo
        assert "[PROTEGIDO]" in conteudo and "texto público" in conteudo


def test_status_hardware():
    ferramentas = FerramentasLinux()
    status = ferramentas.obter_status_hardware()
    assert "cpu_percent" in status
    assert "ram_percent" in status
    assert "disco_percent" in status
    assert isinstance(status["cpu_percent"], (int, float))
    assert isinstance(status["ram_percent"], (int, float))
