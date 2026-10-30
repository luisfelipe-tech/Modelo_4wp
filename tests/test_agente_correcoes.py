"""
tests/test_agente_correcoes.py - Regressões dos bugs encontrados no agente, no cérebro e no HUD:
acento nas opções, cancelamento por substring, pesquisa na web, "não confirmo" e servidor sem travar.
"""
import asyncio
import threading
import time
from unittest.mock import MagicMock

import pytest

from core.agente import AgenteExecucao, normalizar
from core.classificador_modo import ClassificadorModo
from core.cerebro import JarvisCerebro
from ferramentas.basicas import FerramentasBasicas
from core.eventos import barramento
from core.pesquisa_web import PesquisadorWeb


@pytest.fixture(autouse=True)
def _sem_busca_web_real(monkeypatch):
    monkeypatch.setattr(PesquisadorWeb, "buscar_texto", lambda *_a, **_k: [
        {"titulo": "Resultado de teste", "snippet": "Brasília é a capital. resultado achei", "url": "https://example.test"}
    ])
    monkeypatch.setattr(PesquisadorWeb, "buscar_imagens", lambda *_a, **_k: [])


def _agente_consultivo(**kw):
    classificador = ClassificadorModo()
    classificador.processar_comando_configuracao("modo consultivo sempre")
    return AgenteExecucao(classificador_modo=classificador, **kw)


def _agente_direto(**kw):
    classificador = ClassificadorModo()
    classificador.processar_comando_configuracao("modo direto sempre")
    return AgenteExecucao(classificador_modo=classificador, **kw)


def test_normalizar_tira_acento_e_pontuacao():
    assert normalizar("Opção 2!") == "opcao 2"
    assert normalizar("  Não,   CONFIRMO. ") == "nao confirmo"


@pytest.mark.parametrize("clique", ["Opção 2", "opção 2", "a segunda", "2"])
def test_opcao_2_com_acento_funciona(clique):
    agente = _agente_consultivo()
    agente.executar("organize meus arquivos da pasta downloads")
    resp = agente.executar(clique)
    assert "Opção 2" in resp and agente.plano_pendente is None


def test_opcao_1_com_acento_funciona():
    agente = _agente_consultivo()
    agente.executar("refatore o codigo do sistema")
    assert "Opção 1" in agente.executar("Opção 1")


def test_texto_sem_relacao_com_opcoes_nao_escolhe_por_acidente():
    agente = _agente_consultivo()
    agente.executar("refatore o codigo do sistema")
    resp = agente.executar("simples")  # contém "sim" como pedaço de palavra
    assert "Perdoe-me" in resp and agente.plano_pendente is not None


@pytest.mark.parametrize("frase", [
    "preparar o relatório de vendas",
    "separar os arquivos por data",
    "pesquise para mim a capital da Austrália",
    "me lembra de comprar café para a reunião",
])
def test_palavra_para_dentro_da_frase_nao_cancela(frase):
    agente = AgenteExecucao()
    resp = agente.executar(frase)
    assert "interrompida" not in resp.lower() and "cancelada" not in resp.lower()


@pytest.mark.parametrize("frase", ["para", "Jarvis, para", "pare tudo", "cancela tudo", "Cancelar tudo", "espera"])
def test_pedidos_reais_de_parada_cancelam(frase):
    agente = _agente_consultivo()
    agente.executar("refatore o codigo do sistema")
    assert agente.plano_pendente is not None
    resp = agente.executar(frase)
    assert "cancelada" in resp.lower()
    assert agente.plano_pendente is None


def test_resumo_final_executa_o_pedido_de_verdade_e_nao_inventa_tempo():
    relogio = {"t": 100.0}

    def responder(texto, usuario="Felipe"):
        relogio["t"] += 7.0  # o trabalho real leva 7 s
        return "Resposta real do modelo."

    roteador = MagicMock()
    roteador.responder.side_effect = responder
    agente = _agente_consultivo(roteador_llm=roteador, relogio=lambda: relogio["t"])
    agente.executar("refatore o codigo do sistema")
    resp = agente.executar("a recomendada")
    roteador.responder.assert_called_once()
    assert "Resposta real do modelo." in resp
    assert "7.0s" in resp and "2.4" not in resp


# ------------------------------------------------------------------ pesquisa na web
@pytest.mark.parametrize("frase,esperado", [
    ("pesquise a cotação do dólar", "a cotacao do dolar"),
    ("Jarvis, procure receita de bolo na internet", "receita de bolo na internet"),
    ("busque sobre a história do IFRN", "a historia do ifrn"),
    ("pesquise na web notícias de Natal", "noticias de natal"),
])
def test_pesquise_chama_a_busca_na_web(monkeypatch, frase, esperado):
    chamadas = []
    monkeypatch.setattr(PesquisadorWeb, "buscar_texto", lambda _self, q, *_args, **kw: chamadas.append(q) or [
        {"titulo": "Resultado", "snippet": "resultado", "url": "https://example.test"}
    ])
    agente = _agente_direto()
    resp = agente.executar(frase)
    assert chamadas and chamadas[0] == esperado
    assert "resultado" in resp


def test_pesquisa_resume_com_o_llm(monkeypatch):
    monkeypatch.setattr(PesquisadorWeb, "buscar_texto", lambda *_a, **_k: [
        {"titulo": "Capital do Brasil", "snippet": "Brasília é a capital.", "url": "https://example.test"}
    ])
    roteador = MagicMock()
    roteador.responder.return_value = "A capital é Brasília."
    agente = _agente_direto(roteador_llm=roteador)
    resp = agente.executar("pesquise a capital do Brasil")
    assert resp == "A capital é Brasília."
    prompt = roteador.responder.call_args[0][0]
    assert "Brasília é a capital" in prompt and "2 frases" in prompt


def test_pesquisa_sem_internet_avisa_em_vez_de_inventar(monkeypatch):
    monkeypatch.setattr(PesquisadorWeb, "buscar_texto", lambda *_a, **_k: [])
    roteador = MagicMock()
    agente = _agente_direto(roteador_llm=roteador)
    resp = agente.executar("pesquise o clima de amanhã")
    assert "Não consegui obter resultados" in resp
    roteador.responder.assert_not_called()


def test_pesquisa_funciona_no_modo_padrao_do_projeto(monkeypatch):
    """O modo.yaml entregue (direto) não pode cair na encenação de Plano/Opções."""
    monkeypatch.setattr(PesquisadorWeb, "buscar_texto", lambda *_a, **_k: [
        {"titulo": "Resultado", "snippet": "achei", "url": "https://example.test"}
    ])
    resp = _agente_direto().executar("pesquise a capital da França")
    assert "Plano de Execução" not in resp and "achei" in resp


def test_pesquisa_publica_textos_e_imagens_no_hud(monkeypatch):
    textos = [{"titulo": "Fonte real", "snippet": "Trecho publicado", "url": "https://example.test"}]
    imagens = [{"titulo": "Foto real", "url": "https://example.test/foto.jpg"}]
    monkeypatch.setattr(PesquisadorWeb, "buscar_texto", lambda *_a, **_k: textos)
    monkeypatch.setattr(PesquisadorWeb, "buscar_imagens", lambda *_a, **_k: imagens)
    eventos = []
    remover = barramento.inscrever(lambda tipo, dados: eventos.append((tipo, dados)))
    try:
        _agente_direto()._pesquisar_e_resumir("consulta", "pesquise consulta", "Felipe")
    finally:
        remover()
    resultado = [dados for tipo, dados in eventos if tipo == "imagens_encontradas"][-1]
    assert resultado["textos"] == textos
    assert resultado["imagens"] == imagens


# ------------------------------------------------------------------ cérebro: "não confirmo"
@pytest.mark.parametrize("frase", ["não confirmo", "Não, não confirmo", "nao confirmo", "cancelar"])
def test_negativa_nunca_confirma_acao_critica(frase, monkeypatch):
    import subprocess
    disparados = []
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: disparados.append(a))
    cerebro = JarvisCerebro(sintetizador=MagicMock())
    cerebro.acao_pendente = {"tipo": "desligar", "exige_senha": False, "canal": "voz"}
    resp = cerebro.processar_texto(frase)
    assert "cancelada" in resp.lower()
    assert disparados == [] and cerebro.acao_pendente is None


def test_confirmacao_clara_continua_funcionando(monkeypatch):
    import subprocess
    disparados = []
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: disparados.append(a))
    cerebro = JarvisCerebro(sintetizador=MagicMock())
    cerebro.acao_pendente = {"tipo": "reiniciar", "exige_senha": False, "canal": "voz"}
    cerebro.processar_texto("sim, confirmo")
    assert len(disparados) == 1


# ------------------------------------------------------------------ servidor do HUD
def test_servidor_roda_o_cerebro_fora_do_loop_de_eventos():
    """Um cérebro lento (LLM/internet) não pode congelar o loop async do HUD."""
    from interface.servidor import ServidorHUD

    cerebro = MagicMock()
    threads = []

    def lento(texto, canal="texto", usuario="Felipe"):
        threads.append(threading.current_thread())
        time.sleep(0.4)
        return "pronto"

    cerebro.processar_texto.side_effect = lento
    servidor = ServidorHUD(token_sessao="t", cerebro=cerebro)

    async def cenario():
        batimentos = 0

        async def pulsar():
            nonlocal batimentos
            while True:
                await asyncio.sleep(0.05)
                batimentos += 1

        pulso = asyncio.create_task(pulsar())
        resposta = await servidor._processar_no_cerebro("oi", "hud_chat")
        pulso.cancel()
        return resposta, batimentos

    resposta, batimentos = asyncio.run(cenario())
    assert resposta == "pronto"
    assert threads[0] is not threading.main_thread()
    assert batimentos >= 5  # o loop continuou vivo durante os 0,4 s de espera
