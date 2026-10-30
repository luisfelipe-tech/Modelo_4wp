"""
tests/test_chat_web.py - Testa a interface web e a integração do chat de texto.
"""
from types import SimpleNamespace
from unittest.mock import MagicMock
import asyncio

from core.cerebro import JarvisCerebro
from core.eventos import BarramentoEventos
from interfaces.chat_web import criar_interface_gradio
from interface.servidor import ServidorHUD
from core.memoria import GerenciadorMemoria


class MemoriaConversaFalsa:
    def listar_conversas(self, limite=1):
        return [{"id": 1, "titulo": "Teste"}]

    def obter_mensagens(self, *_args, **_kwargs):
        return []

    def adicionar_mensagem(self, *_args, **_kwargs):
        return None


def test_gradio_interface_criacao():
    cerebro = JarvisCerebro()
    app = criar_interface_gradio(cerebro)
    assert app is not None


def test_cerebro_processamento_chat_comandos_fixos():
    cerebro = JarvisCerebro()
    resposta = cerebro.processar_texto("Jarvis, volume em 40%")
    assert "40%" in resposta
    assert "senhor" in resposta.lower()


def test_nova_requisicao_do_cerebro_invalida_a_anterior():
    cerebro = JarvisCerebro()

    primeira, anterior_cancelada = cerebro.iniciar_requisicao()
    segunda, anterior_cancelada_2 = cerebro.iniciar_requisicao()

    assert anterior_cancelada is False
    assert anterior_cancelada_2 is True
    assert primeira.is_set()
    assert not segunda.is_set()
    cerebro.finalizar_requisicao(primeira)
    cerebro.finalizar_requisicao(segunda)


def test_entrada_hud_publica_evento_ao_cancelar_requisicao_anterior(monkeypatch):
    cerebro = SimpleNamespace(sintetizador=SimpleNamespace(interromper=MagicMock(return_value=False)))
    server = ServidorHUD(cerebro=cerebro)
    bus = BarramentoEventos()
    eventos = []
    bus.inscrever(lambda tipo, dados: eventos.append((tipo, dados)))
    monkeypatch.setattr("interface.servidor.barramento", bus)

    primeira, central = server._iniciar_requisicao("hud")
    segunda, central2 = server._iniciar_requisicao("hud")
    server._finalizar_requisicao(primeira, central)
    server._finalizar_requisicao(segunda, central2)

    assert primeira.is_set()
    assert any(tipo == "interrompido" and dados["requisicao"] for tipo, dados in eventos)


def test_servidor_ignora_texto_duplicado_em_menos_de_500ms(monkeypatch):
    import interface.servidor as modulo_servidor

    monkeypatch.setattr(modulo_servidor.time, "monotonic", lambda: 10.0)
    server = ServidorHUD(gerenciador_memoria=MemoriaConversaFalsa())
    mensagens = []

    async def processar(_msg, _websocket, _token):
        mensagens.append("processada")

    monkeypatch.setattr(server, "_tratar_mensagem_cliente_com_token", processar)
    monkeypatch.setattr(server, "_iniciar_requisicao", lambda _origem: (asyncio.Event(), False))
    monkeypatch.setattr(server, "_finalizar_requisicao", lambda *_args: None)

    async def executar():
        await server._tratar_mensagem_cliente({"tipo": "texto", "dados": " Olá "}, None)
        await server._tratar_mensagem_cliente({"tipo": "texto", "dados": "Olá"}, None)

    asyncio.run(executar())
    assert mensagens == ["processada"]


def test_servidor_deduplica_por_id_sem_bloquear_texto_repetido():
    server = ServidorHUD(gerenciador_memoria=MemoriaConversaFalsa())
    processadas = []

    async def processar(msg, _websocket, _token):
        processadas.append(msg["request_id"])

    server._tratar_mensagem_cliente_com_token = processar
    server._iniciar_requisicao = lambda _origem: (asyncio.Event(), False)
    server._finalizar_requisicao = lambda *_args: None

    async def executar():
        await server._tratar_mensagem_cliente(
            {"tipo": "texto", "dados": "repita", "request_id": "a"}, None
        )
        await server._tratar_mensagem_cliente(
            {"tipo": "texto", "dados": "repita", "request_id": "a"}, None
        )
        await server._tratar_mensagem_cliente(
            {"tipo": "texto", "dados": "repita", "request_id": "b"}, None
        )

    asyncio.run(executar())
    assert processadas == ["a", "b"]


def test_ativar_conversa_restaura_historico_e_sessao_de_voz(tmp_path):
    memoria = GerenciadorMemoria(tmp_path / "conversas.db")
    primeira = memoria.criar_conversa("Anterior")
    memoria.adicionar_mensagem(primeira["id"], "usuario", "Lembrete de projeto")
    memoria.adicionar_mensagem(primeira["id"], "assistente", "Contexto recuperado")
    sessao_voz = SimpleNamespace(_conversa_atual_id=None)
    server = ServidorHUD(
        cerebro=SimpleNamespace(sessao_voz=sessao_voz), gerenciador_memoria=memoria
    )
    endpoint = next(
        rota.endpoint for rota in server.app.routes
        if getattr(rota, "path", "") == "/api/conversas/{conversa_id}/ativar"
    )

    resultado = asyncio.run(endpoint(primeira["id"]))
    assert resultado["conversa"]["id"] == primeira["id"]
    assert [m["texto"] for m in resultado["mensagens"]] == [
        "Lembrete de projeto", "Contexto recuperado"
    ]
    assert server._conversa_atual_id == sessao_voz._conversa_atual_id == primeira["id"]


def test_resposta_antiga_nao_e_publicada_depois_da_nova(monkeypatch):
    import interface.servidor as modulo_servidor

    bus = BarramentoEventos()
    eventos = []
    bus.inscrever(lambda tipo, dados: eventos.append((tipo, dados)))
    monkeypatch.setattr(modulo_servidor, "barramento", bus)
    server = ServidorHUD(cerebro=SimpleNamespace(), gerenciador_memoria=MemoriaConversaFalsa())
    entrou_antiga = asyncio.Event()
    liberar_antiga = asyncio.Event()

    async def processar(texto, _canal, _cancelamento=None, _contexto=None):
        if texto == "antiga":
            entrou_antiga.set()
            await liberar_antiga.wait()
            return "resposta antiga"
        return "resposta nova"

    monkeypatch.setattr(server, "_processar_no_cerebro", processar)
    monkeypatch.setattr(server, "_falar_resposta", lambda *_args: None)

    async def executar():
        tarefa_antiga = asyncio.create_task(
            server._tratar_mensagem_cliente({"tipo": "texto", "dados": "antiga"}, None)
        )
        await entrou_antiga.wait()
        await server._tratar_mensagem_cliente(
            {"tipo": "texto", "dados": "nova"}, None
        )
        liberar_antiga.set()
        await tarefa_antiga

    asyncio.run(executar())
    respostas = [
        dados["texto"] for tipo, dados in eventos
        if tipo == "mensagem" and dados.get("origem") == "jarvis"
    ]
    assert respostas == ["resposta nova"]


def test_fala_por_voz_nao_e_republicada_pelo_cerebro():
    """A sessão de voz já publica a fala do usuário; o cérebro não pode duplicá-la."""
    import inspect
    from core.cerebro import JarvisCerebro

    fonte = inspect.getsource(JarvisCerebro.processar_texto)
    assert 'canal not in ["hud", "hud_chat", "voz"]' in fonte
