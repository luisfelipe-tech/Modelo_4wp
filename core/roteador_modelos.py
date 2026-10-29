
"""
core/roteador_modelos.py
Roteador de modelos LLM com fallback entre provedores,
modelos alternativos e Ollama local.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import requests
from dotenv import dotenv_values

from core.auditoria import auditoria
from core.config_loader import ConfigManager
from core.eventos import barramento
from core.rate_limit import RateLimitTracker

PROJETO_DIR = Path(__file__).resolve().parent.parent


class RespostaLLM:
    def __init__(
        self,
        conteudo: str,
        provedor: str,
        modelo: str,
        tokens_prompt: int = 0,
        tokens_resposta: int = 0,
        sucesso: bool = True,
        mensagem_erro: Optional[str] = None,
    ):
        self.conteudo = conteudo
        self.provedor = provedor
        self.modelo = modelo
        self.tokens_prompt = tokens_prompt
        self.tokens_resposta = tokens_resposta
        self.sucesso = sucesso
        self.mensagem_erro = mensagem_erro


class RoteadorModelos:
    """Roteia requisições entre provedores e modelos com fallback."""

    def __init__(
        self,
        config_mgr: Optional[ConfigManager] = None,
        rate_tracker: Optional[RateLimitTracker] = None,
        aviso_voz_cb: Optional[Callable[[str], None]] = None,
        http_client: Optional[Any] = None,
    ):
        self.config_mgr = config_mgr or ConfigManager()
        self.rate_tracker = rate_tracker or RateLimitTracker()
        self.aviso_voz_cb = aviso_voz_cb
        self.http_client = http_client or requests

    def _obter_env_atualizado(self) -> Dict[str, str]:
        """Carrega variáveis do ambiente e do .env do projeto."""
        env_path = PROJETO_DIR / ".env"
        dados = dict(os.environ)

        if env_path.exists():
            carregado = dotenv_values(env_path)
            for chave, valor in carregado.items():
                if valor:
                    dados[chave] = valor

        return dados

    def classificar_categoria(self, mensagem: str) -> str:
        """Classifica a solicitação por categoria."""
        msg = mensagem.lower()

        termos_codigo = [
            "funcao", "def ", "class ", "script", "python",
            "codigo", "implemente", "bug", "terminal", "bash", "regex",
        ]
        if any(termo in msg for termo in termos_codigo):
            return "codigo"

        termos_raciocinio = [
            "por que", "explique detalhadamente", "compare",
            "calcule", "estrategia", "analise", "resumo complexo",
        ]
        if any(termo in msg for termo in termos_raciocinio):
            return "raciocinio"

        termos_conversa = [
            "ola", "bom dia", "boa tarde", "boa noite",
            "como vai", "tudo bem", "quem e voce", "obrigado", "conversa",
        ]
        if any(termo in msg for termo in termos_conversa) or len(msg.split()) <= 4:
            return "conversa"

        return "comando_simples"

    def responder(
        self,
        mensagem: str,
        historico: Optional[List[Dict[str, str]]] = None,
        apenas_local: bool = False,
        usuario: str = "Felipe",
    ) -> str:
        categoria = (
            "somente_local"
            if apenas_local
            else self.classificar_categoria(mensagem)
        )
        resposta = self.enviar_com_fallback(
            mensagem,
            categoria,
            historico=historico,
            usuario=usuario,
        )
        return resposta.conteudo

    def obter_status_provedores(self) -> List[Dict[str, Any]]:
        """Expõe somente se as credenciais estão configuradas, nunca seus valores."""
        cfg = self.config_mgr.carregar_yaml("modelos.yaml", {})
        provedores = cfg.get("provedores", {})
        rotas = cfg.get("rotas", {})
        nomes = list(dict.fromkeys(nome for rota in rotas.values() for nome in rota))
        env = self._obter_env_atualizado()
        status = []
        for nome in nomes:
            info = provedores.get(nome, {})
            env_key = info.get("env_key")
            status.append({
                "provedor": info.get("nome", nome),
                "modelo": info.get("modelo_padrao", ""),
                "tipo": "local" if not env_key else "api",
                "credencial_configurada": None if not env_key else bool(env.get(env_key)),
            })
        return status

    def enviar_com_fallback(
        self,
        mensagem: str,
        categoria: str,
        historico: Optional[List[Dict[str, str]]] = None,
        usuario: str = "Felipe",
        tools: Optional[List[Dict[str, Any]]] = None,
    ) -> RespostaLLM:
        cfg = self.config_mgr.carregar_yaml("modelos.yaml", {})
        provedores_cfg = cfg.get("provedores", {})
        rotas = cfg.get("rotas", {})
        lista_provedores = rotas.get(categoria, ["ollama"])

        env = self._obter_env_atualizado()
        mensagens = self._montar_mensagens(mensagem, historico)
        ultimo_erro = "Nenhum provedor configurado ou disponível."

        for prov_nome in lista_provedores:
            p_info = provedores_cfg.get(prov_nome)
            if not p_info:
                continue

            env_key = p_info.get("env_key")
            api_key = env.get(env_key) if env_key else "local-ollama"

            if env_key and not api_key:
                continue

            base_url = p_info.get("base_url")
            modelos = []

            modelo_principal = p_info.get("modelo_padrao")
            if modelo_principal:
                modelos.append(modelo_principal)

            for modelo_alt in p_info.get("modelos_alternativos", []):
                if modelo_alt and modelo_alt not in modelos:
                    modelos.append(modelo_alt)

            for modelo in modelos:
                bloqueado, _ = self.rate_tracker.esta_bloqueado(
                    prov_nome, modelo
                )
                if bloqueado:
                    continue

                try:
                    barramento.publicar(
                        "modelo_em_uso",
                        {"provedor": prov_nome, "modelo": modelo},
                    )

                    self.rate_tracker.registrar_requisicao_feita(prov_nome)

                    sucesso, resultado, headers, status = self._fazer_requisicao(
                        base_url=base_url,
                        api_key=api_key,
                        modelo=modelo,
                        mensagens=mensagens,
                        tools=tools,
                    )

                    if headers:
                        self.rate_tracker.processar_cabecalhos(
                            prov_nome,
                            modelo,
                            headers,
                            status_code=status,
                        )

                    if sucesso:
                        escolha = resultado.get("choices", [{}])[0]
                        mensagem_resp = escolha.get("message", {})
                        conteudo = mensagem_resp.get("content") or ""
                        usage = resultado.get("usage", {})
                        tokens_p = usage.get("prompt_tokens", 0)
                        tokens_r = usage.get("completion_tokens", 0)

                        self.rate_tracker.registrar_consumo(
                            prov_nome, modelo, tokens_p, tokens_r
                        )

                        try:
                            auditoria.registrar(
                                "llm_resposta_sucesso",
                                {
                                    "provedor": prov_nome,
                                    "modelo": modelo,
                                    "categoria": categoria,
                                },
                                usuario=usuario,
                            )
                        except Exception:
                            pass

                        return RespostaLLM(
                            conteudo=conteudo.strip(),
                            provedor=prov_nome,
                            modelo=modelo,
                            tokens_prompt=tokens_p,
                            tokens_resposta=tokens_r,
                        )

                    detalhe = resultado.get("error", {})
                    if isinstance(detalhe, dict):
                        detalhe = detalhe.get("message", str(detalhe))

                    ultimo_erro = (
                        f"{prov_nome}/{modelo}: HTTP {status}"
                        + (f" — {detalhe}" if detalhe else "")
                    )

                    if status == 429:
                        self.rate_tracker.bloquear_temporariamente(
                            prov_nome, modelo, 60.0
                        )
                        if self.aviso_voz_cb:
                            self.aviso_voz_cb(
                                f"Limite excedido em {prov_nome}. "
                                "Tentando outra alternativa."
                            )
                        break
                    elif status in (401, 403):
                        # Chave inválida ou sem permissão no provedor
                        self.rate_tracker.bloquear_temporariamente(
                            prov_nome, modelo, 120.0
                        )
                        break
                    elif status == 404:
                        # Modelo específico não encontrado neste provedor
                        self.rate_tracker.bloquear_temporariamente(
                            prov_nome, modelo, 120.0
                        )

                except Exception as exc:
                    ultimo_erro = (
                        f"{prov_nome}/{modelo}: "
                        f"{type(exc).__name__}: {exc}"
                    )
                    try:
                        self.rate_tracker.bloquear_temporariamente(
                            prov_nome, modelo, 30.0
                        )
                    except Exception:
                        pass

        # Última tentativa: Ollama local, se configurado.
        p_ollama = provedores_cfg.get("ollama", {})
        modelo_local = p_ollama.get("modelo_padrao", "qwen2.5:3b")

        try:
            sucesso, resultado, _, status = self._fazer_requisicao(
                base_url=p_ollama.get(
                    "base_url", "http://localhost:11434/v1"
                ),
                api_key="local-ollama",
                modelo=modelo_local,
                mensagens=mensagens,
                tools=tools,
            )

            if sucesso:
                escolha = resultado.get("choices", [{}])[0]
                conteudo = escolha.get("message", {}).get("content") or ""
                return RespostaLLM(
                    conteudo=conteudo.strip(),
                    provedor="ollama",
                    modelo=modelo_local,
                )

            detalhe = resultado.get("error", {})
            ultimo_erro += (
                f"; Ollama HTTP {status}: {detalhe}"
            )

        except Exception as exc:
            ultimo_erro += (
                f"; Ollama indisponível: {type(exc).__name__}: {exc}"
            )

        try:
            tratamento = self.config_mgr.obter_personalidade().get(
                "tratamento", "senhor"
            )
        except Exception:
            tratamento = "senhor"

        return RespostaLLM(
            conteudo=(
                f"Perdoe-me, {tratamento}. "
                "Não consegui conectar aos provedores de inteligência."
            ),
            provedor="nenhum",
            modelo="nenhum",
            sucesso=False,
            mensagem_erro=ultimo_erro,
        )

    def _montar_mensagens(
        self,
        mensagem: str,
        historico: Optional[List[Dict[str, str]]],
    ) -> List[Dict[str, str]]:
        """Monta o prompt e inclui as últimas mensagens do histórico."""
        p_info = self.config_mgr.obter_personalidade()
        tratamento = p_info.get("tratamento", "senhor")
        criador = p_info.get("criador", "Luis Felipe Dantas da Costa")

        regras = self.config_mgr.obter_regras()
        regras_texto = ""

        if regras:
            regras_texto = "\nRegras personalizadas ativas do usuário:\n" + "\n".join(
                f"- {regra.get('regra')}"
                for regra in regras
                if isinstance(regra, dict) and regra.get("regra")
            )

        # Injeta memórias persistentes relevantes para a conversa
        memorias_texto = ""
        try:
            from core.memoria import memoria_persistencia
            relevantes = memoria_persistencia.buscar_relevantes(mensagem, limite=3)
            if relevantes:
                memorias_texto = "\nMemórias persistentes do usuário sobre este assunto:\n" + "\n".join(
                    f"- [{m.get('chave')}]: {m.get('conteudo')}" for m in relevantes
                )
        except Exception:
            pass

        system_prompt = (
            "Você é o J.A.R.V.I.S., assistente pessoal inteligente, elegante e "
            "operacional executando em Linux Mint. "
            f"Seu criador é {criador}; quando perguntarem sua identidade ou autoria, responda isso com clareza. "
            f"Trate o usuário por '{tratamento}'. "
            "Seja conciso, normalmente em 2 a 3 frases, exceto quando "
            f"uma explicação longa for solicitada.\n"
            "DIRETRIZES DE ÁUDIO E VOZ:\n"
            "1. Você opera com microfone real ativo via reconhecimento de voz (STT) e síntese de voz (TTS). "
            "Portanto, quando o usuário fala com você ou pergunta se você o ouve, você DE FATO o escuta com clareza. "
            "NUNCA afirme que não pode ouvir, que não tem microfone ou que é apenas um modelo de texto sem audição.\n"
            "2. Diferenciação técnica: o que você recebe é o texto transcrito da fala. "
            "Nunca alegue que analisou diretamente a forma de onda do áudio bruto ou sons não verbais "
            f"a menos que essa análise acústica específica tenha sido fornecida por ferramentas.{regras_texto}{memorias_texto}"
        )

        mensagens = [{"role": "system", "content": system_prompt}]

        if historico:
            for item in historico[-6:]:
                if (
                    isinstance(item, dict)
                    and item.get("role") in ("system", "user", "assistant")
                    and isinstance(item.get("content"), str)
                ):
                    mensagens.append({
                        "role": item["role"],
                        "content": item["content"],
                    })

        mensagens.append({"role": "user", "content": mensagem})
        return mensagens

    def _fazer_requisicao(
        self,
        base_url: str,
        api_key: str,
        modelo: str,
        mensagens: List[Dict[str, str]],
        tools: Optional[List[Dict[str, Any]]] = None,
        timeout: float = 20.0,
    ) -> Tuple[bool, Dict[str, Any], Dict[str, str], int]:
        """Faz a chamada HTTP compatível com a API OpenAI."""
        url = f"{base_url.rstrip('/')}/chat/completions"

        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
            "User-Agent": "Jarvis-Assistant/1.0",
        }

        corpo: Dict[str, Any] = {
            "model": modelo,
            "messages": mensagens,
            "temperature": 0.4,
            "max_tokens": 500,
        }

        if tools:
            corpo["tools"] = tools

        try:
            resp = self.http_client.post(
                url,
                json=corpo,
                headers=headers,
                timeout=timeout,
            )
            headers_dict = dict(resp.headers)

            if resp.status_code == 200:
                return True, resp.json(), headers_dict, 200

            try:
                erro = resp.json()
            except ValueError:
                erro = {"message": resp.text[:1000]}

            return False, {"error": erro}, headers_dict, resp.status_code

        except requests.RequestException as exc:
            return False, {"error": str(exc)}, {}, 0

