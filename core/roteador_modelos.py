"""
core/roteador_modelos.py - Roteador resiliente de modelos LLM com fallback automático,
leitura de cabeçalhos de rate limit e fallback para Ollama local.
"""
from __future__ import annotations

import os
import re
import time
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
    """Roteia requisições entre Groq, Gemini, OpenRouter e Ollama com tolerância a falhas."""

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
        """Carrega dinamicamente o arquivo .env para refletir chaves adicionadas em tempo de execução."""
        env_path = PROJETO_DIR / ".env"
        dados = dict(os.environ)
        if env_path.exists():
            carregado = dotenv_values(env_path)
            for k, v in carregado.items():
                if v:
                    dados[k] = v
        return dados

    def classificar_categoria(self, mensagem: str) -> str:
        """Classifica a solicitação em: codigo, raciocinio, conversa ou comando_simples."""
        msg = mensagem.lower()
        
        # Código
        termos_codigo = ["funcao", "def ", "class ", "script", "python", "codigo", "implemente", "bug", "terminal", "bash", "regex"]
        if any(t in msg for t in termos_codigo):
            return "codigo"

        # Raciocínio
        termos_raciocinio = ["por que", "explique detalhadamente", "compare", "calcule", "estrategia", "analise", "resumo complexo"]
        if any(t in msg for t in termos_raciocinio):
            return "raciocinio"

        # Conversa
        termos_conversa = ["ola", "bom dia", "boa tarde", "boa noite", "como vai", "tudo bem", "quem e voce", "obrigado", "conversa"]
        if any(t in msg for t in termos_conversa) or len(msg.split()) <= 4:
            return "conversa"

        return "comando_simples"

    def responder(
        self,
        mensagem: str,
        historico: Optional[List[Dict[str, str]]] = None,
        apenas_local: bool = False,
        usuario: str = "Felipe",
    ) -> str:
        """Roteia a mensagem e retorna o texto da resposta."""
        categoria = "somente_local" if apenas_local else self.classificar_categoria(mensagem)
        resp = self.enviar_com_fallback(mensagem, categoria, historico=historico, usuario=usuario)
        return resp.conteudo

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
        mensagens_formatadas = self._montar_mensagens(mensagem, historico)

        ultimo_erro = "Nenhum provedor configurado ou disponível."

        for prov_nome in lista_provedores:
            p_info = provedores_cfg.get(prov_nome)
            if not p_info:
                continue

            env_key = p_info.get("env_key")
            api_key = env.get(env_key) if env_key else "local-ollama"

            # Se exige chave e a chave não foi definida, pula silenciosamente
            if env_key and not api_key:
                continue

            modelo = p_info.get("modelo_padrao")
            bloqueado, tempo_restante = self.rate_tracker.esta_bloqueado(prov_nome, modelo)
            if bloqueado:
                continue

            # Tenta chamada
            try:
                barramento.publicar("modelo_em_uso", {"provedor": prov_nome, "modelo": modelo})
                # Publica cotas do dia para o HUD
                try:
                    dados_uso = self.rate_tracker._carregar_dados()
                    hoje = self.rate_tracker._data_hoje_utc()
                    chave = self.rate_tracker._chave(prov_nome, modelo)
                    info_dia = dados_uso.get(hoje, {}).get(chave, {})
                    barramento.publicar("uso_do_dia", {
                        "provedor": prov_nome,
                        "requisicoes": info_dia.get("requisicoes", 0),
                        "tokens": info_dia.get("total_tokens", 0),
                    })
                except Exception:
                    pass
                self.rate_tracker.registrar_requisicao_feita(prov_nome)
                sucesso, resultado, headers, status = self._fazer_requisicao(
                    base_url=p_info.get("base_url"),
                    api_key=api_key,
                    modelo=modelo,
                    mensagens=mensagens_formatadas,
                    tools=tools,
                )

                if headers:
                    self.rate_tracker.processar_cabecalhos(prov_nome, modelo, headers, status_code=status)

                if sucesso:
                    conteudo = resultado.get("choices", [{}])[0].get("message", {}).get("content") or ""
                    usage = resultado.get("usage", {})
                    tokens_p = usage.get("prompt_tokens", 0)
                    tokens_r = usage.get("completion_tokens", 0)
                    self.rate_tracker.registrar_consumo(prov_nome, modelo, tokens_p, tokens_r)

                    auditoria.registrar(
                        "llm_resposta_sucesso",
                        {"provedor": prov_nome, "modelo": modelo, "categoria": categoria},
                        usuario=usuario,
                    )
                    return RespostaLLM(
                        conteudo=conteudo.strip(),
                        provedor=prov_nome,
                        modelo=modelo,
                        tokens_prompt=tokens_p,
                        tokens_resposta=tokens_r,
                    )
                else:
                    ultimo_erro = f"{prov_nome} retornou HTTP {status}"
                    if status == 429:
                        self.rate_tracker.bloquear_temporariamente(prov_nome, modelo, 60.0)
                        if self.aviso_voz_cb:
                            self.aviso_voz_cb(f"Limite excedido no provedor {prov_nome}. Alternando modelo.")
            except Exception as e:
                ultimo_erro = f"{prov_nome} falhou: {str(e)}"
                self.rate_tracker.bloquear_temporariamente(prov_nome, modelo, 30.0)

        # Se todos falharem ou sem chaves, tenta Ollama como fallback final absoluto
        p_ollama = provedores_cfg.get("ollama", {})
        try:
            sucesso, resultado, _, _ = self._fazer_requisicao(
                base_url=p_ollama.get("base_url", "http://localhost:11434/v1"),
                api_key="ollama",
                modelo=p_ollama.get("modelo_padrao", "qwen2.5:3b"),
                mensagens=mensagens_formatadas,
                tools=tools,
            )
            if sucesso:
                conteudo = resultado.get("choices", [{}])[0].get("message", {}).get("content") or ""
                return RespostaLLM(
                    conteudo=conteudo.strip(),
                    provedor="ollama",
                    modelo="qwen2.5:3b",
                )
        except Exception:
            pass

        tratamento = self.config_mgr.obter_personalidade().get("tratamento", "senhor")
        return RespostaLLM(
            conteudo=f"Perdoe-me, {tratamento}. Não consegui conectar aos provedores de inteligência no momento.",
            provedor="nenhum",
            modelo="nenhum",
            sucesso=False,
            mensagem_erro=ultimo_erro,
        )

    def _montar_mensagens(self, mensagem: str, historico: Optional[List[Dict[str, str]]]) -> List[Dict[str, str]]:
        """Monta prompt enxuto e limita o histórico às últimas 4 trocas para economia de tokens."""
        p_info = self.config_mgr.obter_personalidade()
        tratamento = p_info.get("tratamento", "senhor")
        
        regras = self.config_mgr.obter_regras()
        regras_texto = ""
        if regras:
            regras_texto = "\nRegras personalizadas ativas do usuário:\n" + "\n".join(
                f"- {r.get('regra')}" for r in regras if isinstance(r, dict) and r.get("regra")
            )

        system_prompt = (
            f"Você é o J.A.R.V.I.S., assistente pessoal elegante e prestativo em Linux Mint. "
            f"Trate o usuário por '{tratamento}'. "
            f"Seja conciso, elegante e fale em no máximo 2 a 3 frases por padrão, a não ser que uma explicação longa seja solicitada. "
            f"Nunca seja rude.{regras_texto}"
        )

        mensagens = [{"role": "system", "content": system_prompt}]
        if historico:
            # Pega as últimas 6 mensagens
            recortes = historico[-6:]
            for h in recortes:
                if "role" in h and "content" in h:
                    mensagens.append({"role": h["role"], "content": h["content"]})

        mensagens.append({"role": "user", "content": mensagem})
        return mensagens

    def _fazer_requisicao(
        self,
        base_url: str,
        api_key: str,
        modelo: str,
        mensagens: List[Dict[str, str]],
        tools: Optional[List[Dict[str, Any]]] = None,
        timeout: float = 12.0,
    ) -> Tuple[bool, Dict[str, Any], Dict[str, str], int]:
        """Faz a chamada HTTP compatível com OpenAI."""
        url = f"{base_url.rstrip('/')}/chat/completions"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        }
        corpo: Dict[str, Any] = {
            "model": modelo,
            "messages": mensagens,
            "temperature": 0.4,
            "max_tokens": 500,
        }
        if tools:
            corpo["tools"] = tools

        resp = self.http_client.post(url, json=corpo, headers=headers, timeout=timeout)
        headers_dict = dict(resp.headers)
        if resp.status_code == 200:
            return True, resp.json(), headers_dict, 200
        return False, {}, headers_dict, resp.status_code
