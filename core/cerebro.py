"""
core/cerebro.py - Núcleo de processamento e coordenação unificada de chat e voz.
Garante que todas as entradas passem pelo mesmo pipeline, respeitando autenticação,
comandos fixos imediatos e ações sensíveis.
"""
from __future__ import annotations

import inspect
import os
import re
import threading
from typing import Any, Callable, Dict, List, Optional, Tuple

from core.agente import AgenteExecucao, normalizar
from core.auditoria import auditoria
from core.config_loader import ConfigManager
from core.eventos import barramento
from core.gerador_ferramentas import GeradorFerramentas
from core.personalizacao import GerenciadorPersonalizacao
from core.rate_limit import RateLimitTracker
from core.roteador_modelos import RoteadorModelos
from ferramentas.comandos_fixos import ExecutorComandosFixos, ComandoResultado
from voz.stt import TranscritorVoz
from voz.tts import SintetizadorVoz


class JarvisCerebro:
    """Cérebro unificado do assistente Jarvis."""

    def __init__(
        self,
        config_mgr: Optional[ConfigManager] = None,
        executor_fixos: Optional[ExecutorComandosFixos] = None,
        roteador_llm: Optional[RoteadorModelos] = None,
        rate_tracker: Optional[RateLimitTracker] = None,
        personalizacao: Optional[GerenciadorPersonalizacao] = None,
        gerador_ferramentas: Optional[GeradorFerramentas] = None,
        transcritor: Optional[TranscritorVoz] = None,
        sintetizador: Optional[SintetizadorVoz] = None,
        agente_execucao: Optional[AgenteExecucao] = None,
        autenticador: Optional[Any] = None,
    ):
        self.config_mgr = config_mgr or ConfigManager()
        self.rate_tracker = rate_tracker or RateLimitTracker()
        self.personalizacao = personalizacao or GerenciadorPersonalizacao(self.config_mgr)
        self.executor_fixos = executor_fixos or ExecutorComandosFixos(self.config_mgr)
        self.roteador_llm = roteador_llm or RoteadorModelos(self.config_mgr, self.rate_tracker)
        self.gerador_ferramentas = gerador_ferramentas or GeradorFerramentas(self.config_mgr, self.roteador_llm)
        self.agente_execucao = agente_execucao or AgenteExecucao(
            config_mgr=self.config_mgr,
            roteador_llm=self.roteador_llm,
        )
        self.transcritor = transcritor or TranscritorVoz(self.config_mgr)
        self.sintetizador = sintetizador or SintetizadorVoz(self.config_mgr)
        self.autenticador = autenticador

        # Estado da sessão em memória
        self.acao_pendente: Optional[Dict[str, Any]] = None
        self.historico_dialogo: List[Dict[str, str]] = []
        self._lock_requisicao = threading.Lock()
        self._requisicao_atual: Optional[threading.Event] = None

    def iniciar_requisicao(self) -> Tuple[threading.Event, bool]:
        """Inicia uma operação e invalida a requisição anterior, se ainda ativa."""
        with self._lock_requisicao:
            anterior = self._requisicao_atual
            anterior_ativa = bool(anterior and not anterior.is_set())
            if anterior_ativa:
                anterior.set()
            token = threading.Event()
            self._requisicao_atual = token
            return token, anterior_ativa

    def finalizar_requisicao(self, token: threading.Event) -> None:
        with self._lock_requisicao:
            if self._requisicao_atual is token:
                self._requisicao_atual = None

    @staticmethod
    def requisicao_cancelada(token: Optional[threading.Event]) -> bool:
        return bool(token and token.is_set())

    def processar_audio(self, audio: Any, sr: int = 16000, usuario: str = "Felipe") -> Tuple[str, str]:
        """
        Recebe áudio bruto, converte para float32 mono 16kHz, transcreve e executa no cérebro.
        """
        import numpy as np
        if not isinstance(audio, np.ndarray):
            audio = np.array(audio, dtype=np.float32)
        else:
            audio = audio.astype(np.float32)

        # Converter para mono se estéreo
        if audio.ndim > 1:
            audio = audio.mean(axis=1)

        # Normalizar para [-1.0, 1.0] se int16
        if audio.max() > 1.0 or audio.min() < -1.0:
            audio = audio / 32768.0

        texto_transcrito = self.transcritor.transcrever(audio)
        if not texto_transcrito:
            t = self.obter_tratamento()
            return f"Não consegui captar a sua fala, {t}.", ""

        resposta = self.processar_texto(texto_transcrito, canal="audio_direto", usuario=usuario)
        
        # Sintetizar resposta por voz
        if self.sintetizador:
            self.sintetizador.falar_dinamico(resposta, bloqueante=False)

        return resposta, texto_transcrito

    def obter_tratamento(self) -> str:
        p = self.config_mgr.obter_personalidade()
        return p.get("tratamento", "senhor")

    def processar_texto(
        self,
        texto: str,
        canal: str = "texto",
        usuario: str = "Felipe",
        cancelamento: Optional[threading.Event] = None,
        contexto_conversa: Optional[List[Dict[str, str]]] = None,
    ) -> str:
        """
        Processa entrada de texto (do chat web ou STT após verificação).
        No chat local, o usuário já é autenticado pela sessão do sistema operacional.
        """
        if self.requisicao_cancelada(cancelamento):
            return ""
        texto_limpo = texto.strip()
        if not texto_limpo:
            return ""

        texto_norm = texto_limpo.lower()
        contexto = [
            item for item in (contexto_conversa or [])
            if isinstance(item, dict) and item.get("papel") and item.get("texto")
        ]
        self.historico_dialogo = contexto[-20:]
        historico_llm = [
            {
                "role": "user" if item.get("papel") in {"usuario", "user"} else "assistant",
                "content": str(item["texto"]),
            }
            for item in contexto[-12:]
        ]

        # Notifica o HUD sobre a mensagem de entrada se originada fora do HUD
        if canal not in ["hud", "hud_chat"]:
            barramento.publicar("mensagem", {"origem": "usuario", "texto": texto_limpo, "canal": canal})

        t = self.obter_tratamento()

        identidade = normalizar(texto_limpo)
        if re.search(r"\b(quem (?:e|foi) (?:o )?(?:(?:seu|teu) )?(?:criador|criadora)|quem te criou|quem criou voce)\b", identidade):
            criador = self.config_mgr.obter_personalidade().get(
                "criador", "Luis Felipe Dantas da Costa"
            )
            return f"Sou o J.A.R.V.I.S., assistente pessoal criado por {criador}."
        if identidade in {"quem e voce", "qual e seu nome", "qual e o seu nome"}:
            criador = self.config_mgr.obter_personalidade().get(
                "criador", "Luis Felipe Dantas da Costa"
            )
            return f"Sou o J.A.R.V.I.S., criado por {criador} para ser seu assistente pessoal."

        # 1. Tratar ação pendente de confirmação
        if self.acao_pendente is not None:
            return self._resolver_acao_pendente(texto_limpo, usuario)

        # 1.1 Grafo de Conhecimento
        res_grafo = self._processar_grafo(texto_norm)
        if self.requisicao_cancelada(cancelamento):
            return ""
        if res_grafo is not None:
            return res_grafo

        # 1.2 Memória Persistente (Salvar, Esquecer, Consultar)
        res_memoria = self._processar_memoria(texto_limpo, usuario)
        if self.requisicao_cancelada(cancelamento):
            return ""
        if res_memoria is not None:
            return res_memoria

        # 1.3 Imagens e Pesquisa Web
        res_imagens = self._processar_imagens_e_pesquisa(texto_limpo, usuario)
        if self.requisicao_cancelada(cancelamento):
            return ""
        if res_imagens is not None:
            return res_imagens

        # 1.4 Ferramentas Geradas (Nível 3)
        if "desfaz a ultima mudanca" in texto_norm or "desfazer ultima mudanca" in texto_norm or "reverter ferramenta" in texto_norm:
            return self.gerador_ferramentas.desfazer_ultima_mudanca(usuario=usuario)

        if "confirmar ferramenta" in texto_norm:
            return self.gerador_ferramentas.confirmar_e_ativar(usuario=usuario)

        m_aprender = re.search(r"\b(?:aprende|aprenda)\s+a\s+(.+)$", texto_norm)
        if m_aprender:
            resposta = self.gerador_ferramentas.propor_ferramenta(m_aprender.group(1).strip(), usuario=usuario)
            return "" if self.requisicao_cancelada(cancelamento) else resposta

        # 2. Personalização por voz: Regras, Macros e Tratamento
        res_personalizacao = self.personalizacao.processar_personalizacao(texto_limpo, usuario=usuario)
        if self.requisicao_cancelada(cancelamento):
            return ""
        if res_personalizacao is not None:
            return res_personalizacao

        # 3. Acionamento de Macro (Nível 2)
        passos_macro = self.personalizacao.obter_comandos_macro(texto_limpo)
        if passos_macro:
            respostas_macro = []
            for passo in passos_macro:
                resp_p = self.processar_texto(
                    passo, canal=canal, usuario=usuario, cancelamento=cancelamento
                )
                if self.requisicao_cancelada(cancelamento):
                    return ""
                respostas_macro.append(resp_p)
            return f"Macro executada com sucesso, {t}:\n" + "\n".join(respostas_macro)

        # 4. Execução de comandos fixos do sistema (sem gastar tokens/LLM)
        texto_norm = texto_limpo.lower()
        if "quanto ja usei hoje" in texto_norm or "quanto usei hoje" in texto_norm:
            return self.rate_tracker.obter_resumo_uso_hoje()

        if "configurar chave" in texto_norm:
            return "Para configurar chaves de API com segurança, execute no terminal: python -m jarvis.configurar_chaves"

        res_fixo = self.executor_fixos.processar(texto_limpo, usuario=usuario)
        if self.requisicao_cancelada(cancelamento):
            return ""
        if res_fixo.reconhecido:
            if res_fixo.exige_confirmacao:
                self.acao_pendente = {
                    "tipo": res_fixo.comando_pendente,
                    "exige_senha": res_fixo.exige_senha,
                    "canal": canal,
                }
                # Notifica o HUD: ação crítica aguarda confirmação (e senha, se necessário)
                estado_espera = "aguardando_senha" if res_fixo.exige_senha else "aguardando_decisao"
                if self.requisicao_cancelada(cancelamento):
                    return ""
                barramento.publicar("estado", estado_espera)
                barramento.publicar("mensagem", {"origem": "jarvis", "texto": res_fixo.resposta, "canal": canal})
                return res_fixo.resposta
            return res_fixo.resposta

        # 3. Se roteador LLM ou agente de execução estiver disponível
        if self.agente_execucao is not None:
            executar = self.agente_execucao.executar
            argumentos_agente: Dict[str, Any] = {"usuario": usuario}
            if historico_llm:
                try:
                    parametros = inspect.signature(executar).parameters
                    aceita_kwargs = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in parametros.values())
                    if "historico" in parametros or aceita_kwargs:
                        argumentos_agente["historico"] = historico_llm
                except (TypeError, ValueError):
                    pass
            # Mantém o texto original para o roteador reconhecer pesquisa, comandos e APIs.
            resposta = executar(texto_limpo, **argumentos_agente)
            return "" if self.requisicao_cancelada(cancelamento) else resposta

        if self.roteador_llm is not None:
            responder = self.roteador_llm.responder
            argumentos_llm: Dict[str, Any] = {}
            try:
                parametros = inspect.signature(responder).parameters
                aceita_kwargs = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in parametros.values())
                if "historico" in parametros or aceita_kwargs:
                    argumentos_llm["historico"] = historico_llm or None
                if "usuario" in parametros or aceita_kwargs:
                    argumentos_llm["usuario"] = usuario
            except (TypeError, ValueError):
                pass
            resposta = responder(texto_limpo, **argumentos_llm)
            return "" if self.requisicao_cancelada(cancelamento) else resposta

        # Fallback educado inicial enquanto LLM não está conectado
        return f"Comando compreendido, {t}. No momento, o roteador de modelos está em inicialização."

    def _resolver_acao_pendente(self, texto: str, usuario: str) -> str:
        t = self.obter_tratamento()
        pendente = self.acao_pendente
        # Sem acento e por palavra inteira: "não confirmo" tem que CANCELAR, nunca confirmar.
        palavras = set(normalizar(texto).split())
        texto_norm = normalizar(texto)

        if palavras & {"cancela", "cancele", "cancelar", "nao", "esquece", "esqueca", "abortar", "aborta"}:
            self.acao_pendente = None
            auditoria.registrar("acao_critica_cancelada", {"pendente": pendente}, usuario=usuario, sucesso=True)
            return f"Ação cancelada, {t}."

        if "confirmo" in palavras:
            tipo = pendente.get("tipo")
            self.acao_pendente = None
            auditoria.registrar("acao_critica_confirmada", {"tipo": tipo}, usuario=usuario, sucesso=True)

            if tipo == "desligar":
                # Executa o desligamento
                import subprocess
                subprocess.Popen(["systemctl", "poweroff"])
                return f"Desligando o computador agora. Até logo, {t}."
            elif tipo == "reiniciar":
                import subprocess
                subprocess.Popen(["systemctl", "reboot"])
                return f"Reiniciando o sistema agora, {t}."

            return f"Ação confirmada e executada, {t}."

        return f"Aguardando confirmação, {t}. Diga 'sim, confirmo' ou 'cancelar'."

    def _processar_grafo(self, texto_norm: str) -> Optional[str]:
        t = self.obter_tratamento()
        if any(g in texto_norm for g in ["mostre o grafo", "mostrar grafo", "visualizar grafo", "abrir grafo", "expandir grafo", "grafo de conhecimento"]):
            from core.grafo import grafo_conhecimento
            dados_g = grafo_conhecimento.obter_grafo()
            total_n = len(dados_g.get("nos", []))
            total_a = len(dados_g.get("arestas", []))
            barramento.publicar("navegacao_aba", {"aba": "grafo"})
            return f"Exibindo o grafo de conhecimento no HUD, {t}. Atualmente constam {total_n} entidades reais e {total_a} relações registradas."
        return None

    def _processar_memoria(self, texto_limpo: str, usuario: str) -> Optional[str]:
        t = self.obter_tratamento()
        texto_norm = normalizar(texto_limpo)

        # 1. Armazenar / Lembrar (preserva pontuação original do texto_limpo)
        m_salvar = re.search(
            r"^(?:jarvis\s*[,:]?\s*)?(?:por favor\s+)?(?:armazene|guarde|lembre\s*-?\s*se(?: de que)?|salve na memoria)\s+(?:esta informacao|isto|este dado|que)?[:\s]*(.+)$",
            texto_limpo,
            re.IGNORECASE,
        )
        if m_salvar:
            conteudo = m_salvar.group(1).strip()
            if conteudo:
                from core.memoria import memoria_persistencia
                res = memoria_persistencia.salvar(conteudo=conteudo)
                if res.get("confirmado"):
                    auditoria.registrar("memoria_salva", {"chave": res["chave"], "conteudo": conteudo}, usuario=usuario, sucesso=True)
                    return f"Informação gravada e confirmada na memória persistente, {t}: \"{conteudo}\"."

        # 2. Esquecer / Excluir
        m_esquecer = re.search(
            r"^(?:jarvis\s+)?(?:por favor\s+)?(?:esqueca|apague da memoria|exclua a memoria|remova a informacao)\s+(?:sobre\s+)?(.+)$",
            texto_norm,
        )
        if m_esquecer:
            termo = m_esquecer.group(1).strip()
            from core.memoria import memoria_persistencia
            relevantes = memoria_persistencia.buscar_relevantes(termo, limite=1)
            if relevantes:
                mem = relevantes[0]
                sucesso = memoria_persistencia.excluir(mem["id"])
                if sucesso:
                    auditoria.registrar("memoria_excluida", {"id": mem["id"], "chave": mem["chave"]}, usuario=usuario, sucesso=True)
                    return f"A informação sobre \"{mem['chave']}\" foi excluída da memória permanente, {t}."
            return f"Não encontrei nenhuma memória persistente correspondente a \"{termo}\", {t}."

        # 3. Consultar memórias
        if any(p in texto_norm for p in ["o que voce tem salvo", "o que voce sabe sobre", "o que esta salvo", "quais sao minhas memorias", "minhas memorias", "consulte a memoria"]):
            from core.memoria import memoria_persistencia
            m_assunto = re.search(r"(?:sobre|a respeito de)\s+(.+)$", texto_norm)
            if m_assunto:
                termo = m_assunto.group(1).strip()
                relevantes = memoria_persistencia.buscar_relevantes(termo, limite=5)
                if relevantes:
                    itens = "\n".join(f"• [{m['chave']}]: {m['conteudo']}" for m in relevantes)
                    return f"Encontrei as seguintes informações persistidas sobre \"{termo}\", {t}:\n{itens}"
                return f"Não tenho nenhuma informação salva sobre \"{termo}\" na memória persistente, {t}."
            else:
                todas = memoria_persistencia.listar(limite=8)
                if todas:
                    itens = "\n".join(f"• [{m['chave']}]: {m['conteudo']}" for m in todas)
                    return f"Aqui estão as informações salvas na sua memória persistente, {t}:\n{itens}"
                return f"Ainda não há informações armazenadas na memória persistente, {t}."

        return None

    def _processar_imagens_e_pesquisa(self, texto_limpo: str, usuario: str) -> Optional[str]:
        t = self.obter_tratamento()
        texto_norm = normalizar(texto_limpo)

        m_img = re.search(
            r"^(?:jarvis\s+)?(?:por favor\s+)?(?:mostre|mostrar|veja|pesquise|busque)?\s*(?:imagens?|fotos?|figuras?)\s+(?:de|do|da|sobre)?\s+(.+)$",
            texto_norm,
        )
        if m_img or "como e a imagem de" in texto_norm or "foto de" in texto_norm:
            consulta = m_img.group(1).strip() if m_img else texto_norm.replace("como e a imagem de", "").replace("foto de", "").strip()
            from core.pesquisa_web import pesquisador_web
            res = pesquisador_web.formatar_resumo_com_imagens(consulta)
            barramento.publicar("navegacao_aba", {"aba": "pesquisa"})
            barramento.publicar("imagens_encontradas", res)
            total_img = res.get("total_imagens", 0)
            if total_img > 0:
                primeira = res["imagens"][0]
                return f"Localizei {total_img} imagens reais sobre '{consulta}', {t}. Exibindo na galeria do HUD (Fonte: {primeira.get('fonte')})."
            return f"Pesquisei por imagens de '{consulta}', {t}, mas não obtive retornos válidos na web no momento."
        return None
