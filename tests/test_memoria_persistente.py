"""
tests/test_memoria_persistente.py - Testes unitários da Memória Persistente (SQLite).
"""
import pytest
from pathlib import Path
from types import SimpleNamespace
import asyncio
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


def test_criar_renomear_excluir_conversa_em_cascata(db_teste):
    conversa = db_teste.criar_conversa("Projeto local")
    msg = db_teste.adicionar_mensagem(conversa["id"], "usuario", "Olá, Jarvis")

    assert db_teste.renomear_conversa(conversa["id"], "Projeto J.A.R.V.I.S.") is True
    assert db_teste.listar_conversas()[0]["titulo"] == "Projeto J.A.R.V.I.S."
    assert db_teste.excluir_conversa(conversa["id"]) is True
    assert db_teste.obter_mensagens(conversa["id"]) == []
    assert db_teste.buscar_mensagens("Olá") == []

    with db_teste._obter_conexao() as conn:
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM mensagens WHERE id = ?", (msg["id"],)).fetchone()[0] == 0


def test_buscar_mensagens_usa_fts_ou_fallback_like(db_teste):
    conversa = db_teste.criar_conversa()
    db_teste.adicionar_mensagem(conversa["id"], "usuario", "O servidor azul está no laboratório")

    resultado_fts = db_teste.buscar_mensagens("servidor laboratório")
    assert len(resultado_fts) == 1
    assert resultado_fts[0]["conversa_id"] == conversa["id"]

    db_teste._fts5_disponivel = False
    resultado_like = db_teste.buscar_mensagens("servidor azul")
    assert len(resultado_like) == 1
    assert "servidor azul" in resultado_like[0]["texto"]


def test_buscar_conversas_por_titulo_ou_conteudo(db_teste):
    primeira = db_teste.criar_conversa("Projeto Astronomia")
    segunda = db_teste.criar_conversa("Notas pessoais")
    db_teste.adicionar_mensagem(segunda["id"], "usuario", "O telescópio está calibrado")

    por_titulo = db_teste.buscar_conversas("Astronomia")
    por_mensagem = db_teste.buscar_conversas("telescópio")
    assert [item["id"] for item in por_titulo] == [primeira["id"]]
    assert [item["id"] for item in por_mensagem] == [segunda["id"]]


def test_conversas_e_mensagens_persistem_ao_reabrir_banco(tmp_path):
    caminho = tmp_path / "historico.db"
    primeira_instancia = GerenciadorMemoria(db_path=caminho)
    conversa = primeira_instancia.criar_conversa("Sessão persistente")
    primeira_instancia.adicionar_mensagem(conversa["id"], "usuario", "Qual é o status?")
    primeira_instancia.adicionar_mensagem(conversa["id"], "assistente", "Tudo está pronto.")

    reaberto = GerenciadorMemoria(db_path=caminho)
    assert reaberto.listar_conversas()[0]["id"] == conversa["id"]
    assert [m["papel"] for m in reaberto.obter_mensagens(conversa["id"])] == [
        "usuario", "assistente"
    ]
    assert reaberto.obter_mensagens(conversa["id"], limite=1)[0]["texto"] == "Tudo está pronto."


def test_servidor_persiste_mensagens_uma_vez_e_entrega_contexto(tmp_path, monkeypatch):
    import interface.servidor as modulo_servidor
    from interface.servidor import ServidorHUD

    memoria = GerenciadorMemoria(db_path=tmp_path / "servidor.db")
    cerebro = SimpleNamespace()
    servidor = ServidorHUD(cerebro=cerebro, gerenciador_memoria=memoria)
    contextos = []
    monkeypatch.setattr(servidor, "_falar_resposta", lambda *_args: None)

    async def processar(texto, _canal, _cancelamento=None, contexto_conversa=None):
        contextos.append(list(contexto_conversa or []))
        return f"Resposta para {texto}"

    monkeypatch.setattr(servidor, "_processar_no_cerebro", processar)
    monkeypatch.setattr(modulo_servidor, "barramento", SimpleNamespace(publicar=lambda *_args: None))

    async def executar():
        await servidor._tratar_mensagem_cliente(
            {"tipo": "texto", "dados": "Primeira pergunta"}, None
        )
        await servidor._tratar_mensagem_cliente(
            {"tipo": "texto", "dados": "Pergunta seguinte"}, None
        )

    asyncio.run(executar())
    mensagens = memoria.obter_mensagens(servidor._conversa_atual_id)
    assert [m["papel"] for m in mensagens] == ["usuario", "assistente", "usuario", "assistente"]
    assert contextos[0] == []
    assert [(m["papel"], m["texto"]) for m in contextos[1]] == [
        ("usuario", "Primeira pergunta"),
        ("assistente", "Resposta para Primeira pergunta"),
    ]
    assert memoria.listar() == []  # Histórico de conversa não grava memória permanente.

    servidor_reaberto = ServidorHUD(
        cerebro=SimpleNamespace(),
        gerenciador_memoria=GerenciadorMemoria(db_path=tmp_path / "servidor.db"),
    )
    assert servidor_reaberto._conversa_atual_id == servidor._conversa_atual_id


def test_cerebro_inclui_contexto_recente_ao_encaminhar_para_agente():
    cerebro = JarvisCerebro()
    enviados = []
    historicos = []
    cerebro._processar_grafo = lambda _texto: None
    cerebro._processar_memoria = lambda *_args: None
    cerebro._processar_imagens_e_pesquisa = lambda *_args: None
    cerebro.personalizacao.processar_personalizacao = lambda *_args, **_kwargs: None
    cerebro.personalizacao.obter_comandos_macro = lambda _texto: []
    cerebro.executor_fixos.processar = lambda *_args, **_kwargs: SimpleNamespace(
        reconhecido=False, exige_confirmacao=False
    )
    def executar(texto, **kwargs):
        enviados.append(texto)
        historicos.append(kwargs.get("historico"))
        return "Resposta"

    cerebro.agente_execucao = SimpleNamespace(executar=executar)

    resposta = cerebro.processar_texto(
        "Qual foi a decisão?",
        contexto_conversa=[
            {"papel": "usuario", "texto": "Vamos usar SQLite."},
            {"papel": "assistente", "texto": "Decisão registrada."},
        ],
    )

    assert resposta == "Resposta"
    assert enviados[0] == "Qual foi a decisão?"
    assert historicos[0] == [
        {"role": "user", "content": "Vamos usar SQLite."},
        {"role": "assistant", "content": "Decisão registrada."},
    ]
