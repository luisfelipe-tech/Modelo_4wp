"""
tests/test_interface_hud.py - Testes de segurança, websocket, integridade do HUD e paleta laranja.
"""
import json
import re
import asyncio
from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx
import pytest
from starlette.websockets import WebSocket

from core.cerebro import JarvisCerebro
from core.config_loader import ConfigManager
from core.eventos import BarramentoEventos, barramento
from interface.servidor import ServidorHUD
from fastapi import HTTPException


async def _http_get(app, caminho):
    transporte = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transporte, base_url="http://testclient") as cliente:
        return await cliente.get(caminho)


def _rodar_loop_sem_join_do_executor(coro):
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


async def _websocket_direto(servidor, token, mensagens=()):
    recebidas = iter(mensagens)
    saidas = []
    conectou = False

    async def receber():
        nonlocal conectou
        if not conectou:
            conectou = True
            return {"type": "websocket.connect"}
        try:
            return {"type": "websocket.receive", "text": next(recebidas)}
        except StopIteration:
            return {"type": "websocket.disconnect", "code": 1000}

    async def enviar(evento):
        saidas.append(evento)

    scope = {
        "type": "websocket", "asgi": {"version": "3.0"}, "scheme": "ws",
        "server": ("testclient", 80), "client": ("testclient", 12345),
        "path": "/ws", "raw_path": b"/ws", "query_string": b"",
        "headers": [], "subprotocols": [], "state": {}, "app": servidor.app,
    }
    websocket = WebSocket(scope, receber, enviar)
    rota = next(rota for rota in servidor.app.routes if getattr(rota, "path", None) == "/ws")
    await rota.endpoint(websocket, token=token)
    tarefas = list(servidor._tarefas)
    if tarefas:
        await asyncio.gather(*tarefas, return_exceptions=True)
    return saidas


def test_servidor_recusa_conexao_sem_token():
    servidor = ServidorHUD(token_sessao="token_secreto_123")

    # Tentativa de acesso sem token ou com token errado
    resp_sem = asyncio.run(_http_get(servidor.app, "/?token=errado"))
    assert resp_sem.status_code == 403

    # Tentativa com token correto
    resp_ok = asyncio.run(_http_get(servidor.app, "/?token=token_secreto_123"))
    assert resp_ok.status_code == 200


def test_explorador_esconde_caminhos_com_segredos(tmp_path, monkeypatch):
    from ferramentas.sistema_linux import ferramentas_linux

    arquivo = tmp_path / "notas.txt"
    arquivo.write_text("conteúdo")
    monkeypatch.setattr(ferramentas_linux.permissoes, "resolver_caminho", lambda _p: arquivo)
    monkeypatch.setattr(ferramentas_linux.permissoes, "caminho_permitido", lambda _p: True)
    assert ServidorHUD._resolver_arquivo_usuario(str(arquivo)) == arquivo
    assert ServidorHUD._arquivo_sensivel(".env") is True
    assert ServidorHUD._arquivo_sensivel("id_rsa.key") is True

    arquivo_secreto = tmp_path / ".env"
    monkeypatch.setattr(ferramentas_linux.permissoes, "resolver_caminho", lambda _p: arquivo_secreto)
    with pytest.raises(HTTPException) as erro:
        ServidorHUD._resolver_arquivo_usuario(str(arquivo_secreto))
    assert erro.value.status_code == 404


def test_api_salvar_arquivo_exige_confirmacao_explicita(tmp_path, monkeypatch):
    from ferramentas.sistema_linux import ferramentas_linux
    arquivo = tmp_path / "nota.txt"
    servidor = ServidorHUD()
    monkeypatch.setattr(servidor, "_resolver_arquivo_usuario", lambda _c, permitir_novo=False: arquivo)
    chamadas = []
    monkeypatch.setattr(ferramentas_linux, "escrever_arquivo", lambda *a, **kw: (
        chamadas.append((a, kw)) or (True, "salvo", False)
    ))
    rota = next(r.endpoint for r in servidor.app.routes if getattr(r, "path", None) == "/api/sistema/arquivo" and "PUT" in (r.methods or set()))

    with pytest.raises(HTTPException) as erro:
        asyncio.run(rota({"caminho": str(arquivo), "conteudo": "novo"}))
    assert erro.value.status_code == 409 and not chamadas

    resultado = asyncio.run(rota({"caminho": str(arquivo), "conteudo": "novo", "confirmado": True}))
    assert resultado["sucesso"] is True
    assert chamadas[0][1]["confirmar_substituicao"] is True


def test_api_de_tarefas_persistentes_expoe_controle_explicito(monkeypatch):
    import core.tarefas as modulo_tarefas

    class GestorTeste:
        def listar(self, limite):
            return [{"id": "tarefa-1", "estado": "pausada", "etapas": []}]

        def pausar(self, identificador):
            return {"id": identificador, "estado": "pausa_solicitada"}

        def cancelar(self, identificador):
            return {"id": identificador, "estado": "cancelada"}

        def confirmar(self, identificador, retomar=False):
            return {"id": identificador, "estado": "concluida" if retomar else "em_execucao"}

    monkeypatch.setattr(modulo_tarefas, "tarefas_verificadas", GestorTeste())
    servidor = ServidorHUD()
    rotas = {rota.path: rota.endpoint for rota in servidor.app.routes if hasattr(rota, "path") and hasattr(rota, "endpoint")}

    async def executar():
        assert (await rotas["/api/tarefas"](limite=5))[0]["id"] == "tarefa-1"
        assert (await rotas["/api/tarefas/{tarefa_id}/pausar"]("tarefa-1"))["estado"] == "pausa_solicitada"
        assert (await rotas["/api/tarefas/{tarefa_id}/retomar"]("tarefa-1"))["estado"] == "concluida"
        assert (await rotas["/api/tarefas/{tarefa_id}/cancelar"]("tarefa-1"))["estado"] == "cancelada"

    _rodar_loop_sem_join_do_executor(executar())


def test_hud_exibe_controles_para_pausar_retomar_e_cancelar_tarefa():
    from pathlib import Path
    raiz = Path(__file__).parents[1]
    html = (raiz / "interface/web/index.html").read_text(encoding="utf-8")
    js = (raiz / "interface/web/app.js").read_text(encoding="utf-8")
    for identificador in ("btnPausarTarefa", "btnRetomarTarefa", "btnCancelarTarefa"):
        assert f'id="{identificador}"' in html
        assert identificador in js
    assert "/api/tarefas/" in js


def test_controle_hud_alterna_conversa_continua():
    eventos = []
    modos = []
    inicializacoes = []
    configuracao = {}
    sessao = SimpleNamespace(
        em_modo_conversa=False,
        estado="ouvindo",
        _publicar_estado_captura=lambda: eventos.append("captura"),
        iniciar_em_background=lambda saudar=True: inicializacoes.append(saudar),
        config_mgr=SimpleNamespace(
            obter_voz=lambda: dict(configuracao),
            salvar_voz=lambda cfg: configuracao.update(cfg),
        ),
    )
    servidor = ServidorHUD(cerebro=SimpleNamespace(sessao_voz=sessao))
    remover = barramento.inscrever(lambda tipo, dados: modos.append(dados) if tipo == "modo_voz" else None)
    try:
        for ativo in (True, False, True):
            asyncio.run(servidor._tratar_mensagem_cliente_com_token(
                {"tipo": "modo_voz", "dados": {"conversa_continua": ativo}}, None, None
            ))
    finally:
        remover()
    assert sessao.em_modo_conversa is True
    assert sessao.estado == "em conversa"
    assert eventos == ["captura"] * 3
    assert [item["conversa_continua"] for item in modos] == [True, False, True]
    assert configuracao["modo_conversa_inicio"] is True
    assert inicializacoes == [False, False, False]


def test_websocket_seguranca_token():
    servidor = ServidorHUD(token_sessao="token_valido_999")

    rejeitado = _rodar_loop_sem_join_do_executor(_websocket_direto(servidor, "token_falso"))
    assert any(evento["type"] == "websocket.close" and evento.get("code") == 4003 for evento in rejeitado)

    # Conexão WS com token correto conecta e recebe snapshot
    eventos = _rodar_loop_sem_join_do_executor(_websocket_direto(servidor, "token_valido_999"))
    mensagens = [json.loads(evento["text"]) for evento in eventos if evento["type"] == "websocket.send"]
    assert mensagens[0]["tipo"] == "snapshot"
    assert "estado" in mensagens[0]["dados"]


def test_dados_sensiveis_e_senhas_nunca_trafegam():
    bus = BarramentoEventos()
    capturados = []
    bus.inscrever(lambda t, d: capturados.append((t, d)))

    # Simula publicação com dados de senha e áudio bruto
    bus.publicar("autenticacao", {"senha": "12345", "hash": "scrypt$abc", "usuario": "Felipe"})
    bus.publicar("mensagem", "A senha digitada foi 12345")

    assert len(capturados) == 2
    _, dados_auth = capturados[0]
    assert dados_auth["senha"] == "[PROTEGIDO]"
    assert dados_auth["hash"] == "[PROTEGIDO]"

    _, msg_texto = capturados[1]
    assert "12345" not in msg_texto


def test_paleta_orbe_estritamente_laranja():
    """Valida que o arquivo orbe.js e estilo.css não possuem referências a cores vermelhas e mantém o matiz entre 20° e 35°."""
    import re as _re
    from pathlib import Path
    dir_web = Path(__file__).resolve().parent.parent / "interface" / "web"

    js_content = (dir_web / "orbe.js").read_text(encoding="utf-8")
    css_content = (dir_web / "estilo.css").read_text(encoding="utf-8")

    # Garante ausência de valores de cor vermelhos explícitos no CSS/JS
    # (hex, rgb, hsl, nome de cor CSS "red", "crimson", etc.)
    # Palavras em código como "renderizar", "redimensionar" são permitidas.
    PADROES_COR_VERMELHA = [
        r"#[Ff][Ff]0{4}",        # #FF0000
        r"#[Cc][Cc]0{4}",        # #CC0000
        r"rgb\s*\(\s*25[0-5]",   # rgb(255,...) com vermelho puro dominante
        r"hsl\s*\(\s*0\s*,",     # hsl(0, ...)
        r"hsl\s*\(\s*360\s*,",   # hsl(360, ...)
        r"(?<![a-zA-Z_])color\s*[:=]\s*['\"]?red['\"]?",     # color: red
        r"(?<![a-zA-Z_])color\s*[:=]\s*['\"]?crimson['\"]?", # color: crimson
        r"(?<![a-zA-Z_])color\s*[:=]\s*['\"]?#[Ff][Ff]0{4}", # color: #FF0000
        r"(?<![a-zA-Z_])stroke\s*[:=]\s*['\"]?red['\"]?",    # stroke: red
        r"(?<![a-zA-Z_])fill\s*[:=]\s*['\"]?red['\"]?",      # fill: red
    ]
    for padrao in PADROES_COR_VERMELHA:
        assert not _re.search(padrao, js_content), f"Cor vermelha detectada em orbe.js: {padrao}"
        assert not _re.search(padrao, css_content), f"Cor vermelha detectada em estilo.css: {padrao}"

    # Verifica se os limites de matiz estão no range de laranja (20 a 35)
    m = _re.search(r"Math\.max\(20,\s*Math\.min\(35,\s*graus\)\)", js_content)
    assert m is not None, "Limite de matiz 20°–35° não encontrado em orbe.js"


def test_acoes_protegidas_via_websocket_exigem_senha():
    """Garante que comandos de desligar recebidos via HUD seguem o mesmo pipeline protegido."""
    cerebro = JarvisCerebro()
    servidor = ServidorHUD(token_sessao="tok_teste", cerebro=cerebro)
    eventos = []
    desinscrever = barramento.inscrever(lambda t, d: eventos.append((t, d)))

    async def processar_no_teste(texto, canal, *_args, **_kwargs):
        return cerebro.processar_texto(texto, canal=canal)
    servidor._processar_no_cerebro = processar_no_teste
    asyncio.run(servidor._tratar_mensagem_cliente_com_token(
        {"tipo": "texto", "dados": "Jarvis, desligar computador"}, None, None
    ))

    desinscrever()

    # Verifica que a resposta solicitou confirmação e senha, e marcou ação pendente
    mensagens_jarvis = [d["texto"] for t, d in eventos if t == "mensagem" and d.get("origem") == "jarvis"]
    assert any("ação crítica" in m.lower() for m in mensagens_jarvis)
    assert any("confirme" in m.lower() for m in mensagens_jarvis)
    assert cerebro.acao_pendente is not None


def test_senha_nao_trafega_no_websocket():
    """Simula transcrição de senha via HUD e garante que o barramento não expõe a senha literal."""
    eventos_capturados = []
    desins = barramento.inscrever(lambda t, d: eventos_capturados.append((t, d)))

    servidor = ServidorHUD(token_sessao="tok_pwd")
    async def processar_no_teste(texto, canal, *_args, **_kwargs):
        return f"Comando recebido pelo canal {canal}."
    servidor._processar_no_cerebro = processar_no_teste
    asyncio.run(servidor._tratar_mensagem_cliente_com_token(
        {"tipo": "texto", "dados": "minha senha é 99887766"}, None, None
    ))

    desins()

    # Nenhum evento publicado no barramento deve conter a senha literal
    for tipo, dados in eventos_capturados:
        dados_str = json.dumps(dados, ensure_ascii=False)
        assert "99887766" not in dados_str, (
            f"Senha encontrada no barramento (tipo={tipo}): {dados_str[:200]}"
        )


def test_front_nao_renderiza_mensagem_do_usuario_localmente():
    """Regressão: o servidor já publica a mensagem do usuário; o front não pode duplicá-la."""
    from pathlib import Path
    js = (Path(__file__).resolve().parent.parent / "interface" / "web" / "app.js").read_text(encoding="utf8")
    assert "adicionarMensagemChat('usuario'" not in js


def test_hud_tem_copia_por_mensagem_e_exibe_evento_de_latencia():
    from pathlib import Path

    web = Path(__file__).resolve().parent.parent / "interface" / "web"
    js = (web / "app.js").read_text(encoding="utf8")
    html = (web / "index.html").read_text(encoding="utf8")
    assert "navigator.clipboard.writeText(String(texto))" in js
    assert "case 'latencia'" in js
    assert 'id="latenciaAudio"' in html
    css = (web / "estilo.css").read_text(encoding="utf8")
    assert '.hud-btn-voice[aria-pressed="true"]' in css
    assert "background:#d71935" in css


def test_orbe_hud_e_grafo_usam_profundidade_responsiva():
    from pathlib import Path
    web = Path(__file__).resolve().parents[1] / "interface" / "web"
    orbe = (web / "orbe.js").read_text(encoding="utf8")
    app = (web / "app.js").read_text(encoding="utf8")
    css = (web / "estilo.css").read_text(encoding="utf8")
    assert "this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0)" in orbe
    assert "vertices[indice * 3 + 2]" in app
    assert "renderizarPontosGrafoGL" in app
    assert 'id="grafoWebGL"' in (web / "index.html").read_text(encoding="utf8")
    assert "Fallback SVG" in app
    assert "prefers-reduced-motion" in css


def test_hud_expoe_controles_integrados_de_conversa():
    from pathlib import Path
    web = Path(__file__).resolve().parents[1] / "interface" / "web"
    html = (web / "index.html").read_text(encoding="utf8")
    js = (web / "app.js").read_text(encoding="utf8")
    assert 'id="conversaSelect"' in html
    assert 'id="conversaBusca"' in html
    for identificador in ("btnNovaConversa", "btnRenomearConversa", "btnExcluirConversa"):
        assert f'id="{identificador}"' in html
    assert "/api/conversas?busca=" in js
    assert "/ativar`" in js


def test_hud_exibe_estado_real_da_tarefa_e_insere_descricoes_como_texto():
    from pathlib import Path
    js = (Path(__file__).resolve().parents[1] / "interface" / "web" / "app.js").read_text(encoding="utf8")
    inicio = js.index("function atualizarTarefaHUD")
    fim = js.index("function atualizarOpcoesHUD", inicio)
    trecho = js[inicio:fim]
    assert "nao_executada: 'NÃO EXECUTADA'" in trecho
    assert "planejada: 'AGUARDANDO CONFIRMAÇÃO'" in trecho
    assert "li.append(marcador, descricao)" in trecho
    assert "li.innerHTML" not in trecho


def test_configuracao_de_roteamento_manual_tem_seletores_funcionais():
    from pathlib import Path
    web = Path(__file__).resolve().parents[1] / "interface" / "web"
    html = (web / "index.html").read_text(encoding="utf8")
    js = (web / "app.js").read_text(encoding="utf8")
    assert 'id="cfgRoteamentoModo"' in html
    assert 'id="cfgProvedorManual"' in html
    assert 'id="cfgModeloManual"' in html
    assert "carregarSelecaoModelo(configModelosAtual, cfg.provedores || [])" in js
    assert "permitir_fallback" in js
    assert 'id="cfgSomenteLocal"' in html
    assert "somente_local" in js
    assert 'id="aiCusto"' in html
    assert 'id="aiCustoUltima"' in html


def test_botao_tela_cheia_alterna_para_restaurar():
    from pathlib import Path
    web = Path(__file__).resolve().parents[1] / "interface" / "web"
    html = (web / "index.html").read_text(encoding="utf8")
    js = (web / "app.js").read_text(encoding="utf8")
    assert 'id="btnModoTelaCheia"' in html
    assert "modoJanelaAtual === 'tela_cheia' ? 'compacto' : 'tela_cheia'" in js
    assert "'RESTAURAR' : 'TELA CHEIA'" in js


def test_painel_ia_exibe_status_e_metrica_da_resposta():
    from pathlib import Path
    web = Path(__file__).resolve().parents[1] / "interface" / "web"
    html = (web / "index.html").read_text(encoding="utf8")
    js = (web / "app.js").read_text(encoding="utf8")
    assert 'id="aiStatus"' in html
    assert 'id="aiLatencia"' in html
    assert 'id="aiTokensUltima"' in html
    assert "case 'ia_status'" in js
    assert "dados.tokens_disponiveis === true" in js


def test_grafo_oferece_edicao_de_nos_relacoes_e_historico():
    from pathlib import Path
    web = Path(__file__).resolve().parents[1] / "interface" / "web"
    html = (web / "index.html").read_text(encoding="utf8")
    js = (web / "app.js").read_text(encoding="utf8")
    assert 'id="btnGrafoNovoNo"' in html
    assert 'id="btnGrafoNovaRelacao"' in html
    assert 'id="btnGrafoHistorico"' in html
    assert "grafoConhecimento" not in js
    assert "editarPonto" in js and "editarRelacao" in js
    assert "grafoInspectorBody').prepend" in js
    assert "textContent = typeof valor" in js
    assert "Projeção esférica em 3D" in js
    assert "function animarGrafo(ts)" in js
    assert "grafoFpsAtual < grafoFpsAlvo * 0.55" in js
    assert "grafoFpsAlvo = Math.max(30, Math.min(60" in js


def test_rotas_crud_do_grafo_validam_relacoes_e_historico(tmp_path, monkeypatch):
    from core.grafo import GrafoConhecimento
    import core.grafo as modulo_grafo
    from core.memoria import GerenciadorMemoria

    grafo = GrafoConhecimento(tmp_path / "grafo.db")
    monkeypatch.setattr(modulo_grafo, "grafo_conhecimento", grafo)
    servidor = ServidorHUD(gerenciador_memoria=GerenciadorMemoria(tmp_path / "memoria.db"))

    async def rota(path, method="POST"):
        item = next(r for r in servidor.app.routes if getattr(r, "path", "") == path and method in r.methods)
        return item.endpoint

    async def executar():
        criar_no = await rota("/api/grafo/nos")
        primeiro = await criar_no({"nome": "Novo", "tipo": "Teste"})
        segundo = grafo.adicionar_no("segundo", "Segundo", "Teste")
        criar_aresta = await rota("/api/grafo/arestas")
        relacao = await criar_aresta({"origem": primeiro["id"], "destino": segundo["id"], "tipo": "liga"})
        assert relacao["origem"] == primeiro["id"]
        with pytest.raises(HTTPException) as erro:
            await criar_aresta({"origem": "ausente", "destino": segundo["id"], "tipo": "inválida"})
        assert erro.value.status_code == 400
        editar = await rota("/api/grafo/nos/{no_id}", "PUT")
        alterado = await editar(primeiro["id"], {"nome": "Editado", "tipo": "Projeto"})
        assert alterado["nome"] == "Editado"
        historico = await rota("/api/grafo/historico", "GET")
        assert any(item["entidade_id"] == primeiro["id"] for item in await historico())

    asyncio.run(executar())


def test_rotas_base_documental_indexam_buscam_e_excluem(tmp_path, monkeypatch):
    import core.base_conhecimento as modulo_base
    import interface.servidor as modulo_servidor
    base = modulo_base.BaseConhecimento(tmp_path / "base.db")
    arquivo = tmp_path / "guia.md"
    arquivo.write_text("Guia local para operação offline do JARVIS.", encoding="utf-8")
    monkeypatch.setattr(modulo_base, "base_conhecimento", base)
    monkeypatch.setattr(ServidorHUD, "_resolver_arquivo_usuario", classmethod(lambda cls, caminho: arquivo))
    class LoopTeste:
        async def run_in_executor(self, _executor, funcao, *args):
            return funcao(*args)
    monkeypatch.setattr(modulo_servidor.asyncio, "get_running_loop", lambda: LoopTeste())
    servidor = ServidorHUD()
    rotas = {(r.path, tuple(sorted(r.methods or []))): r.endpoint for r in servidor.app.routes if hasattr(r, "methods")}

    async def executar():
        documento = await rotas[("/api/conhecimento/documentos", ("POST",))]({"caminho": str(arquivo)})
        assert documento["nome"] == "guia.md"
        busca = await rotas[("/api/conhecimento/busca", ("GET",))](q="operação offline")
        assert busca[0]["sha256"] == documento["sha256"]
        assert "operação offline" in busca[0]["trecho"]
        assert await rotas[("/api/conhecimento/documentos/{documento_id}", ("DELETE",))](documento["id"]) == {"sucesso": True}
        assert await rotas[("/api/conhecimento/documentos", ("GET",))]() == []

    asyncio.run(executar())


def test_ui_base_local_exibe_fontes_com_dom_seguro():
    from pathlib import Path
    html = (Path(__file__).parents[1] / "interface/web/index.html").read_text(encoding="utf-8")
    js = (Path(__file__).parents[1] / "interface/web/app.js").read_text(encoding="utf-8")
    assert "BASE DE CONHECIMENTO LOCAL" in html
    assert "/api/conhecimento/documentos" in js
    assert "trecho.textContent = item.trecho" in js
