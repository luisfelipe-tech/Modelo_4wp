"""
tests/test_grafo_conhecimento.py - Testes unitários do Grafo de Conhecimento persistente.
"""
import pytest
from core.grafo import GrafoConhecimento


@pytest.fixture
def grafo_teste(tmp_path):
    caminho = tmp_path / "teste_grafo.db"
    return GrafoConhecimento(db_path=caminho)


def test_semear_dados_iniciais(grafo_teste):
    dados = grafo_teste.obter_grafo()
    nos = dados["nos"]
    arestas = dados["arestas"]

    assert len(nos) >= 8
    assert len(arestas) >= 8

    nomes_nos = [n["nome"] for n in nos]
    assert "Felipe" in nomes_nos
    assert "J.A.R.V.I.S. Core" in nomes_nos
    assert "Orbe & HUD" in nomes_nos
    assert "Transcrição de Voz (STT)" in nomes_nos


def test_adicionar_e_remover_no(grafo_teste):
    grafo_teste.adicionar_no(
        no_id="servidor_backup",
        nome="Servidor de Backup",
        tipo="Infraestrutura",
        descricao="Servidor NAS para backups diários",
        propriedades={"ip": "10.0.0.5", "protocolo": "SSH/RSYNC"},
    )

    grafo_teste.adicionar_aresta(
        origem="jarvis_core",
        destino="servidor_backup",
        tipo="sincroniza_com",
        peso=0.9,
    )

    dados = grafo_teste.obter_grafo()
    nos_ids = [n["id"] for n in dados["nos"]]
    assert "servidor_backup" in nos_ids

    # Remove o nó
    sucesso = grafo_teste.remover_no("servidor_backup")
    assert sucesso is True

    dados_depois = grafo_teste.obter_grafo()
    nos_ids_depois = [n["id"] for n in dados_depois["nos"]]
    assert "servidor_backup" not in nos_ids_depois


def test_sincronizacao_com_memoria(grafo_teste):
    grafo_teste.sincronizar_memoria(
        memoria_id=42,
        chave="preferencia_cafe",
        categoria="pessoal",
        conteudo="Café espresso sem açúcar",
    )

    dados = grafo_teste.obter_grafo()
    nos_ids = [n["id"] for n in dados["nos"]]
    assert "mem_42" in nos_ids

    no_mem = next(n for n in dados["nos"] if n["id"] == "mem_42")
    assert "preferencia_cafe" in no_mem["nome"]
    assert "espresso" in no_mem["descricao"]
