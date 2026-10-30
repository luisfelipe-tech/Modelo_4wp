"""
tests/test_roteador_modelos.py - Testes do roteador de modelos, fallback, rate limits e sem chaves.
"""
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from core.rate_limit import RateLimitTracker
from core.roteador_modelos import RoteadorModelos, RespostaLLM
from core.cerebro import JarvisCerebro


@pytest.fixture
def rate_tracker(tmp_path):
    return RateLimitTracker(caminho_arquivo=tmp_path / "uso_modelos.json")


def test_classificacao_categoria():
    roteador = RoteadorModelos()
    assert roteador.classificar_categoria("crie uma funcao python para calcular fibonacci") == "codigo"
    assert roteador.classificar_categoria("por que o ceu e azul? explique detalhadamente") == "raciocinio"
    assert roteador.classificar_categoria("ola, bom dia jarvis") == "conversa"
    assert roteador.classificar_categoria("verifique as noticias de hoje") == "comando_simples"


def test_executor_de_engenharia_nao_abre_dotenv(monkeypatch):
    roteador = RoteadorModelos()
    monkeypatch.setenv("JARVIS_ENGINEERING_TEST", "1")
    with patch("core.roteador_modelos.dotenv_values", side_effect=AssertionError("não deve abrir .env")):
        assert roteador._obter_env_atualizado()["JARVIS_ENGINEERING_TEST"] == "1"


def test_especificacao_extensa_de_software_recebe_mais_saida_e_tempo(rate_tracker):
    mock_http = MagicMock()
    resp = MagicMock(status_code=200, headers={})
    resp.json.return_value = {
        "message": {"role": "assistant", "content": "Implementação detalhada."},
        "prompt_eval_count": 100, "eval_count": 300,
    }
    mock_http.post.return_value = resp
    roteador = RoteadorModelos(rate_tracker=rate_tracker, http_client=mock_http)
    pedido = ("Desenvolva um software com API, interface e testes, respeitando todos estes requisitos. "
              + "Implemente cada requisito detalhadamente e documente a solução. " * 15)
    with patch.object(roteador, "_obter_env_atualizado", return_value={}):
        resposta = roteador.responder(pedido)
    assert resposta == "Implementação detalhada."
    chamada = mock_http.post.call_args
    assert chamada.kwargs["timeout"] == 240.0
    assert chamada.kwargs["json"]["options"]["num_predict"] == 2200
    assert "especificações extensas de software" in chamada.kwargs["json"]["messages"][0]["content"]


def test_leitura_cabecalhos_rate_limit(rate_tracker):
    # Simula resposta com headers de limite
    headers_429 = {"retry-after": "45"}
    rate_tracker.processar_cabecalhos("groq", "llama-3.3-70b-versatile", headers_429, status_code=429)

    bloqueado, tempo = rate_tracker.esta_bloqueado("groq", "llama-3.3-70b-versatile")
    assert bloqueado is True
    assert 40 <= tempo <= 50


def test_consumo_diario_persistido(rate_tracker):
    rate_tracker.registrar_consumo("gemini", "gemini-2.5-flash", tokens_prompt=120, tokens_resposta=80)
    rate_tracker.registrar_consumo("gemini", "gemini-2.5-flash", tokens_prompt=50, tokens_resposta=30)

    resumo = rate_tracker.obter_resumo_uso_hoje()
    assert "gemini:gemini-2.5-flash" in resumo
    assert "2 requisições" in resumo
    assert "280 tokens" in resumo


def test_fallback_automatico_em_erro_429(tmp_path, rate_tracker):
    # Mock do cliente HTTP
    mock_http = MagicMock()

    # Primeira chamada (Groq) retorna 429; Segunda chamada (Gemini) retorna 200
    resp_429 = MagicMock()
    resp_429.status_code = 429
    resp_429.headers = {"retry-after": "30"}
    resp_429.json.return_value = {}

    resp_200 = MagicMock()
    resp_200.status_code = 200
    resp_200.headers = {}
    resp_200.json.return_value = {
        "choices": [{"message": {"content": "Olá, senhor! Resposta do Gemini."}}],
        "usage": {"prompt_tokens": 15, "completion_tokens": 10},
    }

    mock_http.post.side_effect = [resp_429, resp_200]

    roteador = RoteadorModelos(rate_tracker=rate_tracker, http_client=mock_http)
    # Injeta chaves no env simulado
    with patch.object(roteador, "_obter_env_atualizado", return_value={"GROQ_API_KEY": "fake-groq", "GEMINI_API_KEY": "fake-gemini"}):
        res = roteador.enviar_com_fallback("Como vai?", "conversa")
        assert res.sucesso is True
        assert res.provedor == "gemini"
        assert "Resposta do Gemini" in res.conteudo


def test_sem_chaves_faz_fallback_direto_ollama(rate_tracker):
    mock_http = MagicMock()
    resp_ollama = MagicMock()
    resp_ollama.status_code = 200
    resp_ollama.headers = {}
    resp_ollama.json.return_value = {
        "message": {"role": "assistant", "content": "Resposta local via Ollama."},
        "prompt_eval_count": 10,
        "eval_count": 8,
    }
    mock_http.post.return_value = resp_ollama

    roteador = RoteadorModelos(rate_tracker=rate_tracker, http_client=mock_http)
    # Sem nenhuma chave no .env
    with patch.object(roteador, "_obter_env_atualizado", return_value={}):
        res = roteador.enviar_com_fallback("Teste offline", "conversa")
        assert res.sucesso is True
        assert res.provedor == "ollama"
        assert "Resposta local via Ollama" in res.conteudo
    assert rate_tracker.obter_uso_hoje() == {"requisicoes": 1, "tokens": 18}
    chamada = mock_http.post.call_args
    assert chamada.args[0] == "http://localhost:11434/api/chat"
    assert chamada.kwargs["json"]["model"] == "qwen3:1.7b"
    assert chamada.kwargs["json"]["options"]["num_ctx"] == 40960
    assert chamada.kwargs["json"]["think"] is False


def test_selecao_manual_usa_modelo_escolhido(rate_tracker, monkeypatch):
    from core.eventos import BarramentoEventos
    import core.roteador_modelos as modulo_roteador
    bus = BarramentoEventos()
    eventos = []
    bus.inscrever(lambda tipo, dados: eventos.append((tipo, dados)))
    monkeypatch.setattr(modulo_roteador, "barramento", bus)
    http = MagicMock()
    resp = MagicMock(status_code=200, headers={})
    resp.json.return_value = {
        "choices": [{"message": {"content": "Resposta escolhida"}}],
        "usage": {"prompt_tokens": 3, "completion_tokens": 4},
    }
    http.post.return_value = resp
    roteador = RoteadorModelos(rate_tracker=rate_tracker, http_client=http)
    config = roteador.config_mgr.obter_modelos()
    config["roteamento_manual"] = {
        "modo": "manual", "provedor": "groq",
        "modelo": "llama-3.1-8b-instant", "permitir_fallback": False,
    }
    roteador.config_mgr.salvar_modelos(config)

    with patch.object(roteador, "_obter_env_atualizado", return_value={"GROQ_API_KEY": "fake"}):
        resultado = roteador.enviar_com_fallback("Olá", "conversa")

    assert resultado.sucesso is True
    assert resultado.provedor == "groq"
    assert http.post.call_count == 1
    assert http.post.call_args.kwargs["json"]["model"] == "llama-3.1-8b-instant"
    status_ia = [dados for tipo, dados in eventos if tipo == "ia_status"]
    assert [item["estado"] for item in status_ia] == ["em_andamento", "concluido"]
    assert status_ia[-1]["provedor"] == "groq"
    assert status_ia[-1]["tokens_disponiveis"] is True
    assert status_ia[-1]["latencia_ms"] >= 0


def test_privacidade_local_impede_chamada_a_provedor_remoto(tmp_path, rate_tracker):
    from core.config_loader import ConfigManager
    config_mgr = ConfigManager(tmp_path / "config")
    config_mgr.salvar_modelos({
        "provedores": {"ollama": {"nome": "Ollama", "base_url": "http://127.0.0.1:11434/v1",
                                    "env_key": None, "modelo_padrao": "qwen3:1.7b", "contexto": 4096}},
        "rotas": {"conversa": ["groq", "ollama"], "comando_simples": ["groq", "ollama"]},
        "roteamento_manual": {"modo": "automatico", "somente_local": True},
    })
    http = MagicMock()
    resposta = MagicMock(status_code=200, headers={})
    resposta.json.return_value = {"message": {"content": "Resposta local"}, "prompt_eval_count": 2, "eval_count": 3}
    http.post.return_value = resposta
    roteador = RoteadorModelos(config_mgr=config_mgr, rate_tracker=rate_tracker, http_client=http)
    resultado = roteador.responder("Olá")
    assert resultado == "Resposta local"
    assert http.post.call_count == 1
    assert "127.0.0.1:11434" in http.post.call_args.args[0]


def test_roteamento_de_tarefas_simples_adapta_latencia_medida(rate_tracker):
    roteador = RoteadorModelos(rate_tracker=rate_tracker)
    roteador._registrar_latencia("conversa", "groq", "fast", 280)
    roteador._registrar_latencia("conversa", "groq", "fast", 250)
    roteador._registrar_latencia("conversa", "groq", "fast", 260)
    roteador._registrar_latencia("conversa", "ollama", "local", 80)
    roteador._registrar_latencia("conversa", "ollama", "local", 90)
    roteador._registrar_latencia("conversa", "ollama", "local", 85)
    assert roteador._ordenar_por_latencia(
        ["groq", "ollama"], "conversa",
        {"groq": {"modelo_padrao": "fast"}, "ollama": {"modelo_padrao": "local"}},
    ) == ["ollama", "groq"]
    assert roteador._ordenar_por_latencia(
        ["groq", "ollama"], "codigo", {}
    ) == ["groq", "ollama"]


def test_openrouter_cost_real_aparece_no_uso_e_na_sessao(rate_tracker, monkeypatch):
    from core.eventos import BarramentoEventos
    import core.roteador_modelos as modulo_roteador
    bus = BarramentoEventos()
    eventos = []
    bus.inscrever(lambda tipo, dados: eventos.append((tipo, dados)))
    monkeypatch.setattr(modulo_roteador, "barramento", bus)
    http = MagicMock()
    resposta = MagicMock(status_code=200, headers={})
    resposta.json.return_value = {
        "choices": [{"message": {"content": "Resposta"}}],
        "usage": {"prompt_tokens": 8, "completion_tokens": 4, "cost": 0.00125},
    }
    http.post.return_value = resposta
    roteador = RoteadorModelos(rate_tracker=rate_tracker, http_client=http)
    config = roteador.config_mgr.obter_modelos()
    config["roteamento_manual"] = {"modo": "manual", "provedor": "openrouter", "modelo": "meta-llama/llama-3.3-70b-instruct:free", "permitir_fallback": False}
    roteador.config_mgr.salvar_modelos(config)
    with patch.object(roteador, "_obter_env_atualizado", return_value={"OPENROUTER_API_KEY": "fake"}):
        assert roteador.enviar_com_fallback("Olá", "conversa").sucesso
    assert http.post.call_args.kwargs["json"]["usage"] == {"include": True}
    assert rate_tracker.obter_uso_hoje()["custo_usd_informado"] == pytest.approx(0.00125)
    status = [dados for tipo, dados in eventos if tipo == "ia_status" and dados.get("estado") == "concluido"][-1]
    assert status["custo_usd_informado"] == pytest.approx(0.00125)
    assert status["custo_sessao_usd_informado"] == pytest.approx(0.00125)


def test_selecao_manual_sem_fallback_nao_tenta_outro_provedor(rate_tracker):
    http = MagicMock()
    http.post.side_effect = ConnectionError("rede fora")
    roteador = RoteadorModelos(rate_tracker=rate_tracker, http_client=http)
    config = roteador.config_mgr.obter_modelos()
    config["roteamento_manual"] = {
        "modo": "manual", "provedor": "groq",
        "modelo": "llama-3.1-8b-instant", "permitir_fallback": False,
    }
    roteador.config_mgr.salvar_modelos(config)

    with patch.object(roteador, "_obter_env_atualizado", return_value={"GROQ_API_KEY": "fake"}):
        resultado = roteador.enviar_com_fallback("Olá", "conversa")

    assert resultado.sucesso is False
    assert http.post.call_count == 1


def test_ollama_indisponivel_nao_e_chamado_duas_vezes(rate_tracker):
    mock_http = MagicMock()
    falha = MagicMock()
    falha.status_code = 503
    falha.headers = {}
    falha.json.return_value = {"error": "indisponível"}
    mock_http.post.return_value = falha
    roteador = RoteadorModelos(rate_tracker=rate_tracker, http_client=mock_http)
    with patch.object(roteador, "_obter_env_atualizado", return_value={}):
        resposta = roteador.enviar_com_fallback("Teste local", "conversa")
    assert resposta.sucesso is False
    assert mock_http.post.call_count == 1


def test_cerebro_consulta_uso_hoje(tmp_path):
    tracker = RateLimitTracker(caminho_arquivo=tmp_path / "uso.json")
    tracker.registrar_consumo("ollama", "qwen2.5:3b", 100, 50)
    cerebro = JarvisCerebro(rate_tracker=tracker)

    resposta = cerebro.processar_texto("Jarvis, quanto ja usei hoje?")
    assert "ollama:qwen2.5:3b" in resposta
    assert "150 tokens" in resposta
