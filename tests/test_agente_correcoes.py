"""
tests/test_agente_correcoes.py - Regressões dos bugs encontrados no agente, no cérebro e no HUD:
acento nas opções, cancelamento por substring, pesquisa na web, "não confirmo" e servidor sem travar.
"""
import asyncio
import subprocess
import threading
import time
from pathlib import Path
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


def test_modo_consultivo_nao_simula_plano_ou_progresso():
    eventos = []
    remover = barramento.inscrever(lambda tipo, dados: eventos.append((tipo, dados)))
    try:
        resposta = _agente_consultivo().executar("organize meus arquivos da pasta downloads")
    finally:
        remover()
    assert "não executei" in resposta.lower()
    assert "não representa um plano persistente" in resposta.lower()
    assert not [dados for tipo, dados in eventos if tipo == "tarefa"]
    assert not [dados for tipo, dados in eventos if tipo == "opcoes"]


def test_modo_consultivo_responde_consulta_local_sem_progresso_ficticio():
    eventos = []
    remover = barramento.inscrever(lambda tipo, dados: eventos.append((tipo, dados)))
    try:
        resposta = _agente_consultivo().executar("que horas são?")
    finally:
        remover()
    assert "Hoje é" in resposta
    assert not [dados for tipo, dados in eventos if tipo == "tarefa"]


def test_tarefa_generica_sem_roteador_nao_responde_feito():
    resposta = _agente_direto().executar("refatore o código deste projeto")
    assert "não executei" in resposta.lower()
    assert "não vou afirmar" in resposta.lower()


def test_modelo_nao_finge_executar_operacao_sem_ferramenta():
    roteador = MagicMock()
    roteador.responder.return_value = "Feito, criei os arquivos."
    resposta = _agente_direto(roteador_llm=roteador).executar(
        "Jarvis, crie um arquivo chamado teste.py"
    )
    roteador.responder.assert_not_called()
    assert "não executei" in resposta.lower()
    assert "não vou afirmar" in resposta.lower()


def test_agente_lista_diretorio_somente_pela_ferramenta_com_permissao():
    class FerramentaLeitura:
        def __init__(self, sucesso=True):
            self.chamadas = []
            self.sucesso = sucesso

        def listar_diretorio(self, caminho, usuario="Felipe"):
            self.chamadas.append((caminho, usuario))
            if not self.sucesso:
                return False, "Acesso negado."
            return True, [{"tipo": "arquivo", "nome": "notas.txt"}]

    ferramenta = FerramentaLeitura()
    resposta = _agente_direto(ferramentas_linux=ferramenta).executar(
        "Jarvis, liste os arquivos da pasta ~/Downloads", usuario="Felipe"
    )
    assert ferramenta.chamadas == [("~/Downloads", "Felipe")]
    assert "Diretório consultado" in resposta and "notas.txt" in resposta


def test_agente_nao_marca_listagem_bloqueada_como_concluida():
    class FerramentaBloqueada:
        def listar_diretorio(self, caminho, usuario="Felipe"):
            return False, "Acesso negado."

    resposta = _agente_direto(ferramentas_linux=FerramentaBloqueada()).executar(
        "liste arquivos da pasta /etc"
    )
    assert "acesso negado" in resposta.lower()
    assert "diretório consultado" not in resposta.lower()


def test_agente_consulta_metricas_locais_sem_provedor_remoto():
    class FerramentaStatus:
        def obter_status_hardware(self):
            return {"cpu_percent": 12.5, "ram_percent": 44.0}

    resposta = _agente_direto(ferramentas_linux=FerramentaStatus()).executar(
        "qual é o status do sistema"
    )
    assert "Status do sistema verificado" in resposta
    assert "12.5" in resposta and "44.0" in resposta


def _ferramenta_escrita_teste(monkeypatch, destino, nivel="autorizado"):
    from ferramentas.sistema_linux import FerramentasLinux
    ferramenta = FerramentasLinux()
    monkeypatch.setattr(ferramenta.permissoes, "resolver_caminho", lambda _c: destino)
    monkeypatch.setattr(ferramenta.permissoes, "caminho_permitido", lambda _p: True)
    monkeypatch.setattr(ferramenta.permissoes, "nivel_operacao", lambda _op: nivel)
    return ferramenta


def test_criacao_de_arquivo_por_chat_grava_e_verifica_conteudo(tmp_path, monkeypatch):
    destino = tmp_path / "nota.txt"
    ferramenta = _ferramenta_escrita_teste(monkeypatch, destino)
    agente = _agente_direto(ferramentas_linux=ferramenta)

    pendente = agente.executar(
        f"Jarvis, crie um arquivo {destino} com conteúdo: primeira linha\nsegunda linha"
    )

    assert "altera dados" in pendente
    assert not destino.exists()
    resposta = agente.executar("sim, confirmo")
    assert "Arquivo gravado e verificado" in resposta
    assert destino.read_text() == "primeira linha\nsegunda linha"
    assert agente.operacao_pendente is None


def test_sobrescrita_pede_confirmacao_antes_de_fazer_backup(tmp_path, monkeypatch):
    destino = tmp_path / "config.txt"
    destino.write_text("original")
    ferramenta = _ferramenta_escrita_teste(monkeypatch, destino)
    agente = _agente_direto(ferramentas_linux=ferramenta)
    pedido = f"crie arquivo {destino} com conteúdo: alterado"

    resposta = agente.executar(pedido)
    assert "Ainda não fiz alterações" in resposta
    assert destino.read_text() == "original"
    assert not destino.with_suffix(".txt.bak").exists()

    agente.executar("simples")
    assert destino.read_text() == "original"
    confirmado = agente.executar("sim, confirmo")
    assert "Arquivo gravado e verificado" in confirmado
    assert destino.read_text() == "alterado"
    assert destino.with_suffix(".txt.bak").read_text() == "original"


def test_cancelar_escrita_pendente_nao_altera_arquivo(tmp_path, monkeypatch):
    destino = tmp_path / "config.txt"
    destino.write_text("original")
    agente = _agente_direto(ferramentas_linux=_ferramenta_escrita_teste(monkeypatch, destino))
    agente.executar(f"crie arquivo {destino} com conteúdo: alterado")

    resposta = agente.executar("cancelar")

    assert "cancelada" in resposta.lower()
    assert agente.operacao_pendente is None
    assert destino.read_text() == "original"


def test_escrita_por_chat_bloqueia_caminhos_de_credenciais(tmp_path, monkeypatch):
    destino = tmp_path / ".env"
    agente = _agente_direto(ferramentas_linux=_ferramenta_escrita_teste(monkeypatch, destino))

    resposta = agente.executar(f"crie arquivo {destino} com conteúdo: TOKEN=valor")

    assert "credenciais" in resposta.lower()
    assert not destino.exists()


def test_confirmacao_de_escrita_expira(tmp_path, monkeypatch):
    destino = tmp_path / "config.txt"
    destino.write_text("original")
    agora = [100.0]
    ferramenta = _ferramenta_escrita_teste(monkeypatch, destino)
    agente = _agente_direto(ferramentas_linux=ferramenta, relogio=lambda: agora[0])
    agente.executar(f"crie arquivo {destino} com conteúdo: novo")
    agora[0] += 121
    resposta = agente.executar("sim, confirmo")
    assert "expirou" in resposta.lower()
    assert agente.operacao_pendente is None
    assert destino.read_text() == "original"


def test_confirmacao_revalida_caminho_autorizado(tmp_path, monkeypatch):
    destino = tmp_path / "config.txt"
    destino.write_text("original")
    outro = tmp_path / "outro.txt"
    ferramenta = _ferramenta_escrita_teste(monkeypatch, destino)
    agente = _agente_direto(ferramentas_linux=ferramenta)
    agente.executar(f"crie arquivo {destino} com conteúdo: novo")
    monkeypatch.setattr(ferramenta.permissoes, "resolver_caminho", lambda _c: outro)

    resposta = agente.executar("sim, confirmo")

    assert "destino mudou" in resposta.lower()
    assert destino.read_text() == "original"
    assert not outro.exists()


def test_chat_le_arquivo_autorizado_e_roda_comando_git_allowlisted(tmp_path, monkeypatch):
    destino = tmp_path / "codigo.txt"
    destino.write_text("linha real")
    ferramenta = _ferramenta_escrita_teste(monkeypatch, destino)
    agente = _agente_direto(ferramentas_linux=ferramenta)
    resposta = agente.executar(f"leia arquivo {destino}")
    assert "Arquivo lido e verificado" in resposta and "linha real" in resposta

    chamadas = []
    monkeypatch.setattr("core.agente.subprocess.run", lambda argv, **kw: (
        chamadas.append((argv, kw)) or subprocess.CompletedProcess(argv, 0, "## branch\n", "")
    ))
    resposta = agente.executar("verifique o estado do git")
    assert "código 0" in resposta and "## branch" in resposta
    assert chamadas[0][0] == ["git", "status", "--short", "--branch"]
    assert "shell" not in chamadas[0][1]


def test_execucao_de_teste_allowlisted_exige_confirmacao_e_revalida(monkeypatch):
    class GerenciadorTeste:
        def criar_tarefa_testes(self, arquivo, solicitante):
            return {"id": "tarefa-teste", "arquivo": arquivo}

    agente = _agente_direto(gerenciador_tarefas=GerenciadorTeste())
    chamadas = []
    monkeypatch.setattr(
        agente, "_executar_testes_verificados",
        lambda caminho, usuario, tarefa_id: chamadas.append((caminho, usuario, tarefa_id)) or "Pytest terminou.",
    )
    pedido = "rode os testes de tests/test_agente_correcoes.py"

    resposta = agente.executar(pedido)
    assert "Ainda não iniciei" in resposta
    assert not chamadas
    assert agente.operacao_pendente["tarefa_id"] == "tarefa-teste"

    resultado = agente.executar("confirmo")
    assert resultado == "Pytest terminou."
    assert len(chamadas) == 1
    assert chamadas[0][0].name == "test_agente_correcoes.py"
    assert chamadas[0][1] == "Felipe"
    assert chamadas[0][2] == "tarefa-teste"


def test_validacao_completa_persistente_exige_confirmacao(monkeypatch):
    class GerenciadorTeste:
        canceladas = []

        def criar_validacao_projeto(self, solicitante):
            assert solicitante == "Felipe"
            return {"id": "validacao-teste"}

        def cancelar(self, identificador):
            self.canceladas.append(identificador)

    gestor = GerenciadorTeste()
    agente = _agente_direto(gerenciador_tarefas=gestor)
    chamadas = []
    monkeypatch.setattr(
        agente, "_executar_validacao_projeto",
        lambda tarefa_id: chamadas.append(tarefa_id) or "Validação terminou.",
    )

    preparada = agente.executar("valide o projeto")
    assert "Ainda não iniciei" in preparada
    assert agente.operacao_pendente["tarefa_id"] == "validacao-teste"
    assert not chamadas
    assert agente.executar("confirmo") == "Validação terminou."
    assert chamadas == ["validacao-teste"]


def test_cancelar_validacao_completa_cancela_tarefa_persistida():
    class GerenciadorTeste:
        canceladas = []

        def criar_validacao_projeto(self, _solicitante):
            return {"id": "validacao-cancelada"}

        def cancelar(self, identificador):
            self.canceladas.append(identificador)

    gestor = GerenciadorTeste()
    agente = _agente_direto(gerenciador_tarefas=gestor)
    agente.executar("valide o projeto")

    resposta = agente.executar("cancelar")

    assert "cancelada" in resposta.lower()
    assert gestor.canceladas == ["validacao-cancelada"]


def test_executor_testes_usa_argv_fixo_e_compara_diff(monkeypatch):
    class GerenciadorTeste:
        def criar_tarefa_testes(self, arquivo, solicitante):
            return {"id": "fixa"}

        def confirmar(self, identificador):
            assert identificador == "fixa"
            return {"id": identificador, "estado": "concluida", "resultado": {}, "etapas": [
                {"acao": "pytest", "resumo": "3 aprovados, 0 falhos, 0 sem execução"},
                {"acao": "verificar_diff", "resumo": "diff limpo"},
            ]}

    agente = _agente_direto(gerenciador_tarefas=GerenciadorTeste())
    caminho = Path(__file__).resolve()

    resposta = agente._executar_testes_verificados(caminho, "Felipe")

    assert "3 aprovados" in resposta and "diff limpo" in resposta
    assert "concluida" in resposta


def test_executor_testes_nao_declara_sucesso_se_diff_mudar(monkeypatch):
    class GerenciadorTeste:
        def criar_tarefa_testes(self, arquivo, solicitante):
            return {"id": "falha"}

        def confirmar(self, identificador):
            return {"id": identificador, "estado": "falhou", "resultado": {}, "etapas": [
                {"acao": "pytest", "resumo": "1 aprovados, 0 falhos, 0 sem execução"},
                {"acao": "verificar_diff", "resumo": "diff ou estado Git inesperado"},
            ]}

    agente = _agente_direto(gerenciador_tarefas=GerenciadorTeste())
    resposta = agente._executar_testes_verificados(Path(__file__).resolve(), "Felipe")
    assert "Tarefa falhou" in resposta and "diff ou estado Git inesperado" in resposta


def test_comando_shell_arbitrario_nao_e_executado_pelo_agente(monkeypatch):
    agente = _agente_direto()
    chamadas = []
    monkeypatch.setattr("core.agente.subprocess.run", lambda *a, **k: chamadas.append((a, k)))
    resposta = agente.executar("execute git status; cat /etc/passwd")
    assert chamadas == []
    assert "não executei" in resposta.lower()


@pytest.mark.parametrize("frase", [
    "preparar o relatório de vendas",
    "separar os arquivos por data",
    "pesquise para mim a capital da Austrália",
    "me lembra de comprar café para a reunião",
])
def test_palavra_para_dentro_da_frase_nao_cancela(frase):
    resposta = AgenteExecucao().executar(frase)
    assert "interrompida" not in resposta.lower() and "cancelada" not in resposta.lower()


@pytest.mark.parametrize("frase", ["para", "Jarvis, para", "pare tudo", "cancela tudo", "Cancelar tudo", "espera"])
def test_cancelamento_sem_tarefa_nao_inventa_estado(frase):
    resposta = _agente_consultivo().executar(frase)
    assert "interrompida" in resposta.lower()


def test_resposta_do_modelo_nao_e_reportada_como_execucao():
    roteador = MagicMock()
    roteador.responder.return_value = "A refatoração foi concluída."
    resposta = _agente_consultivo(roteador_llm=roteador).executar("refatore o codigo do sistema")
    roteador.responder.assert_not_called()
    assert "não executei" in resposta.lower()
    assert "não representa um plano persistente" in resposta.lower()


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

    # asyncio.run aguarda o encerramento do executor padrão; neste ambiente o
    # join desse executor trava mesmo depois do worker terminar. Fechar o loop
    # diretamente preserva a validação de concorrência sem deixar a suíte presa.
    loop = asyncio.new_event_loop()
    try:
        resposta, batimentos = loop.run_until_complete(cenario())
    finally:
        loop.close()
    assert resposta == "pronto"
    assert threads[0] is not threading.main_thread()
    assert batimentos >= 5  # o loop continuou vivo durante os 0,4 s de espera
