"""
tests/test_memoria_persistente.py - Testes unitários da Memória Persistente (SQLite).
"""
import pytest
from pathlib import Path
from core.cerebro import JarvisCerebro
from core.memoria import GerenciadorMemoria


@pytest.fixture
def db_teste(tmp_path):
    caminho = tmp_path / "teste_memoria.db"
    return GerenciadorMemoria(db_path=caminho)


def test_salvar_e_obter_memoria(db_teste):
    res = db_teste.salvar(
        conteudo="O usuário prefere respostas técnicas diretas sem rodeios.",
        chave="preferencia_estilo",
        categoria="preferencia",
        tags="estilo,resposta",
    )
    assert res["id"] is not None
    assert res["chave"] == "preferencia_estilo"
    assert res["confirmado"] is True

    mem = db_teste.obter_por_id(res["id"])
    assert mem is not None
    assert "respostas técnicas" in mem["conteudo"]

    mem_chave = db_teste.obter_por_chave("preferencia_estilo")
    assert mem_chave is not None
    assert mem_chave["id"] == res["id"]


def test_atualizar_e_excluir_memoria(db_teste):
    res = db_teste.salvar(conteudo="Projeto Moodle Mobile", chave="proj_moodle")
    mid = res["id"]

    # Atualizar
    sucesso_up = db_teste.atualizar(mid, conteudo="Projeto Moodle Mobile versão 2.0")
    assert sucesso_up is True
    mem_up = db_teste.obter_por_id(mid)
    assert "versão 2.0" in mem_up["conteudo"]

    # Excluir
    sucesso_del = db_teste.excluir(mid)
    assert sucesso_del is True
    assert db_teste.obter_por_id(mid) is None


def test_buscar_relevantes(db_teste):
    db_teste.salvar(conteudo="Meu gato se chama Sherlock", chave="pet_gato")
    db_teste.salvar(conteudo="Reunião com a equipe de desenvolvimento às 14h", chave="reuniao_dev")
    db_teste.salvar(conteudo="Gosto de café sem açúcar pela manhã", chave="gosto_cafe")

    relevantes = db_teste.buscar_relevantes("Qual é o nome do meu gato?", limite=2)
    assert len(relevantes) >= 1
    assert "Sherlock" in relevantes[0]["conteudo"]


def test_exportar_e_importar_json(db_teste, tmp_path):
    db_teste.salvar(conteudo="Dado A", chave="chave_a")
    db_teste.salvar(conteudo="Dado B", chave="chave_b")

    json_str = db_teste.exportar_json()
    assert "chave_a" in json_str
    assert "chave_b" in json_str

    novo_db = GerenciadorMemoria(db_path=tmp_path / "novo.db")
    importados = novo_db.importar_json(json_str)
    assert importados == 2
    assert len(novo_db.listar()) == 2


def test_cerebro_comandos_memoria():
    cerebro = JarvisCerebro()
    # Salvar
    resp_salvar = cerebro.processar_texto("Jarvis, armazene esta informação: O servidor de teste está no IP 192.168.1.100")
    assert "gravada e confirmada" in resp_salvar
    assert "192.168.1.100" in resp_salvar

    # Consultar
    resp_consulta = cerebro.processar_texto("Jarvis, o que você tem salvo sobre servidor de teste?")
    assert "192.168.1.100" in resp_consulta

    # Esquecer
    resp_esquecer = cerebro.processar_texto("Jarvis, esqueça a informação sobre servidor de teste")
    assert "excluída da memória permanente" in resp_esquecer
