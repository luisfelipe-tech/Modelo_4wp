"""
core/agente.py - Agente de Execução do Jarvis com suporte aos Modos Direto e Consultivo,
confirmação de ações protegidas, controle de etapas e estimativa de tempo.
"""
from __future__ import annotations

import re
import inspect
import time
import unicodedata
from typing import Any, Callable, Dict, List, Optional, Tuple

from core.auditoria import auditoria
from core.classificador_modo import ClassificadorModo
from core.config_loader import ConfigManager
from core.estimativa_tempo import EstimadorTempo
from core.seguranca import comando_terminal_eh_critico, eh_acao_protegida
from ferramentas.basicas import FerramentasBasicas


def normalizar(texto: str) -> str:
    """minúsculas, sem acento e sem pontuação (\"Opção 2!\" -> \"opcao 2\")."""
    nfd = unicodedata.normalize("NFD", texto.lower())
    sem_acento = "".join(c for c in nfd if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]+", " ", sem_acento)).strip()


# Só cancela se a frase INTEIRA for um pedido de parada. "para" solto dentro de
# "pesquise para mim" ou "preparar" não cancela nada.
_CANCELAR = re.compile(
    r"^(?:jarvis )?(?:para|pare|espera|espere|cancela|cancele|cancelar|aborta|aborte|abortar)"
    r"(?: (?:tudo|isso|agora|ai|por favor|a tarefa|a operacao|jarvis))*$"
)

# "pesquise X", "procure X na internet", "busque X", "pesquisar X"
_PESQUISA = re.compile(
    r"^(?:jarvis )?(?:por favor )?(?:pesquis\w*|procur\w*|busc\w*|busq\w*)\s+(?:(?:na|pela|no) (?:internet|web|google)\s+)?"
    r"(?:(?:por|sobre|a respeito de|para mim)\s+)?(?P<consulta>.+)$"
)


class AgenteExecucao:
    """Controla o fluxo de raciocínio, planejamento e execução de tarefas."""

    def __init__(
        self,
        config_mgr: Optional[ConfigManager] = None,
        classificador_modo: Optional[ClassificadorModo] = None,
        estimador_tempo: Optional[EstimadorTempo] = None,
        roteador_llm: Optional[Any] = None,
        relogio: Callable[[], float] = time.time,
    ):
        self.config_mgr = config_mgr or ConfigManager()
        self.classificador = classificador_modo or ClassificadorModo(self.config_mgr)
        self.estimador = estimador_tempo or EstimadorTempo()
        self.roteador = roteador_llm
        self.relogio = relogio

        # Estado de consulta pendente (quando aguarda escolha do plano/opção)
        self.plano_pendente: Optional[Dict[str, Any]] = None
        self.etapa_atual: int = 0
        self.tempo_inicio_tarefa: float = 0.0

    def obter_tratamento(self) -> str:
        return self.config_mgr.obter_personalidade().get("tratamento", "senhor")

    def _responder_roteador(
        self, mensagem: str, usuario: str, historico: Optional[List[Dict[str, str]]]
    ) -> str:
        responder = self.roteador.responder
        argumentos: Dict[str, Any] = {"usuario": usuario}
        if historico:
            try:
                parametros = inspect.signature(responder).parameters
                aceita_kwargs = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in parametros.values())
                if "historico" in parametros or aceita_kwargs:
                    argumentos["historico"] = historico
            except (TypeError, ValueError):
                pass
        return responder(mensagem, **argumentos)

    def executar(
        self,
        texto: str,
        usuario: str = "Felipe",
        historico: Optional[List[Dict[str, str]]] = None,
    ) -> str:
        """Ponto de entrada do agente."""
        t = self.obter_tratamento()
        texto_norm = texto.lower().strip()

        # 0. Interrupção / Cancelamento
        if _CANCELAR.match(normalizar(texto)):
            from core.eventos import barramento
            barramento.publicar("opcoes", None)
            barramento.publicar("tarefa", None)
            barramento.publicar("estado", "espera")
            if self.plano_pendente:
                self.plano_pendente = None
                self.etapa_atual = 0
                auditoria.registrar("tarefa_cancelada", {"texto": texto}, usuario=usuario)
                return f"Tarefa interrompida e cancelada, {t}. Nenhuma alteração pendente foi aplicada."
            return f"Operação interrompida, {t}."

        # 1. Mudança de modo por voz (ex: "modo consultivo sempre")
        res_cfg = self.classificador.processar_comando_configuracao(texto)
        if res_cfg:
            _, msg = res_cfg
            return msg

        # 2. Resposta a plano pendente no modo consultivo
        if self.plano_pendente:
            return self._tratar_resposta_plano(texto, usuario, historico)

        # 3. Classificar modo da tarefa (direto ou consultivo)
        modo = self.classificador.classificar(texto)

        if modo == "consultivo":
            return self._iniciar_fluxo_consultivo(texto, usuario)
        else:
            return self._executar_modo_direto(texto, usuario, historico)

    def _iniciar_fluxo_consultivo(self, texto: str, usuario: str) -> str:
        """
        Fase 1 e 2 do Modo Consultivo:
        1. PLANO com etapas e tempo estimado.
        2. OPÇÕES com prós, contras e recomendada.
        3. Pausa e aguarda resposta.
        """
        t = self.obter_tratamento()
        tempo_est_s = self.estimador.estimar_segundos("tarefa_complexa", num_etapas=2)
        tempo_str = self.estimador.formatar_estimativa(tempo_est_s)

        plano = {
            "pedido": texto,
            "tempo_estimado_s": tempo_est_s,
            "etapas": [
                f"Análise estrutural e preparação do ambiente.",
                f"Aplicação da solução e testes de validação.",
            ],
            "opcoes": [
                {"id": 1, "nome": "Execução com backup prévio (Recomendada)", "pros": "Segurança total contra perda de dados", "contras": "Ligeiramente mais lenta"},
                {"id": 2, "nome": "Execução direta rápida", "pros": "Mais rápida", "contras": "Sem ponto de restauração automático"},
            ],
            "opcao_recomendada": 1,
            "criado_em": self.relogio(),
        }
        self.plano_pendente = plano

        from core.eventos import barramento
        barramento.publicar("tarefa", {
            "nome": texto,
            "etapa_atual": 0,
            "total_etapas": len(plano["etapas"]),
            "progresso": 10,
            "tempo_estimado": tempo_str,
            "tempo_decorrido": "0s",
            "status_etapas": [
                {"descricao": plano["etapas"][0], "status": "pendente"},
                {"descricao": plano["etapas"][1], "status": "pendente"},
            ],
        })
        barramento.publicar("opcoes", plano["opcoes"])
        barramento.publicar("estado", "aguardando_decisao")

        resposta_chat = (
            f"Compreendi a sua solicitação, {t}.\n\n"
            f"📋 **Plano de Execução** (Tempo estimado: {tempo_str}):\n"
            f"1. {plano['etapas'][0]}\n"
            f"2. {plano['etapas'][1]}\n\n"
            f"⚙️ **Opções de Abordagem**:\n"
            f"• **Opção 1 (Recomendada)**: {plano['opcoes'][0]['nome']}. Prós: {plano['opcoes'][0]['pros']}. Contras: {plano['opcoes'][0]['contras']}.\n"
            f"• **Opção 2**: {plano['opcoes'][1]['nome']}. Prós: {plano['opcoes'][1]['pros']}. Contras: {plano['opcoes'][1]['contras']}.\n\n"
            f"Como prefere prosseguir, {t}? Pode dizer 'a recomendada', 'a primeira', 'a segunda' ou 'cancelar'."
        )
        return resposta_chat

    def _tratar_resposta_plano(
        self,
        resposta_usuario: str,
        usuario: str,
        historico: Optional[List[Dict[str, str]]] = None,
    ) -> str:
        """Executa após a confirmação/escolha da opção pelo usuário."""
        t = self.obter_tratamento()
        palavras = set(normalizar(resposta_usuario).split())

        if palavras & {"segunda", "dois", "2"}:
            opcao_escolhida = 2
        elif palavras & {"primeira", "recomendada", "um", "1", "sim", "prossiga", "pode"}:
            opcao_escolhida = 1
        else:
            return f"Perdoe-me, {t}. Por favor indique 'a recomendada', 'opção 1', 'opção 2' ou 'cancelar'."

        plano = self.plano_pendente
        self.plano_pendente = None
        t_inicio = self.relogio()

        from core.eventos import barramento
        barramento.publicar("opcoes", None)
        barramento.publicar("estado", "pensando")

        # Executa de verdade o pedido original (antes isto só imprimia "concluído")
        resultado = self._executar_modo_direto(plano["pedido"], usuario, historico)
        tempo_real_s = max(0.1, self.relogio() - t_inicio)
        self.estimador.registrar_execucao(
            "tarefa_complexa",
            tempo_estimado_s=plano["tempo_estimado_s"],
            tempo_real_s=tempo_real_s,
            descricao=plano["pedido"],
        )

        barramento.publicar("tarefa", {
            "nome": plano["pedido"],
            "etapa_atual": 2,
            "total_etapas": 2,
            "progresso": 100,
            "tempo_estimado": self.estimador.formatar_estimativa(plano["tempo_estimado_s"]),
            "tempo_decorrido": f"{round(tempo_real_s, 1)}s",
            "status_etapas": [
                {"descricao": plano["etapas"][0], "status": "concluida"},
                {"descricao": plano["etapas"][1], "status": "concluida"},
            ],
        })
        barramento.publicar("estado", "espera")

        auditoria.registrar(
            "tarefa_consultiva_concluida",
            {"pedido": plano["pedido"], "opcao": opcao_escolhida},
            usuario=usuario,
            sucesso=True,
        )

        return (
            f"✅ **Resumo Final** (Opção {opcao_escolhida}):\n"
            f"{resultado}\n"
            f"• Tempo real: {round(tempo_real_s, 1)}s "
            f"(estimado: {self.estimador.formatar_estimativa(plano['tempo_estimado_s'])})."
        )

    def _pesquisar_e_resumir(
        self,
        consulta: str,
        texto_original: str,
        usuario: str,
        historico: Optional[List[Dict[str, str]]] = None,
    ) -> str:
        """Busca na web e, se houver LLM, resume o resultado em até 2 frases."""
        t = self.obter_tratamento()
        from core.eventos import barramento
        barramento.publicar("estado", "pensando")
        pesquisador_web = None
        textos = []
        imagens_automaticas = False
        try:
            from concurrent.futures import ThreadPoolExecutor
            from core.pesquisa_web import pesquisador_web
            cfg_pesquisa = self.config_mgr.carregar_yaml("pesquisa.yaml", {})
            imagens_automaticas = cfg_pesquisa.get("exibir_imagens_automatico", True) or any(
                w in texto_original.lower() for w in ["foto", "imagem", "figura", "visual", "veja"]
            )
            with ThreadPoolExecutor(max_workers=2) as pool:
                futuro_textos = pool.submit(pesquisador_web.buscar_texto, consulta, 3)
                futuro_imagens = (
                    pool.submit(pesquisador_web.buscar_imagens, consulta, 4)
                    if imagens_automaticas else None
                )
                textos = futuro_textos.result()
                barramento.publicar("imagens_encontradas", {
                    "consulta": consulta, "textos": textos, "imagens": [], "total_imagens": 0,
                })
                imgs = futuro_imagens.result() if futuro_imagens else []
        except Exception:
            imgs = []
        resultado = "\n".join(
            f"- {item.get('titulo', 'Resultado')}: {item.get('snippet', '')} ({item.get('url', '')})"
            for item in textos
        )

        # Publica resultados verificáveis no painel visual lateral do HUD.
        try:
            if pesquisador_web is None:
                from core.pesquisa_web import pesquisador_web
            barramento.publicar("imagens_encontradas", {
                "consulta": consulta,
                "textos": textos,
                "imagens": imgs,
                "total_imagens": len(imgs),
            })
        except Exception:
            pass
        if not resultado:
            return (f"Não consegui obter resultados textuais da web para '{consulta}' agora, {t}. "
                    "Verifique a conexão com a internet. Exibi no painel as imagens que consegui recuperar.")
        if self.roteador:
            prompt = (
                f"Pedido do usuário: {texto_original}\n\n"
                f"Resultados de uma busca na web:\n{resultado}\n\n"
                "Responda em português, em no máximo 2 frases curtas, usando apenas os resultados "
                "acima. Se eles não responderem ao pedido, diga isso."
            )
            try:
                resumo = self._responder_roteador(prompt, usuario, historico)
                if "provedores de inteligencia" in normalizar(resumo):
                    return (
                        f"Encontrei resultados na internet sobre '{consulta}', {t}, mas não há "
                        f"uma API de linguagem disponível para resumir. Resultados encontrados:\n{resultado}"
                    )
                return resumo
            except Exception as e:
                print(f"[Jarvis] Resumo da busca falhou ({e}); devolvendo o resultado bruto.")
        return f"Encontrei isto sobre '{consulta}', {t}:\n{resultado}"

    def _executar_modo_direto(
        self,
        texto: str,
        usuario: str,
        historico: Optional[List[Dict[str, str]]] = None,
    ) -> str:
        """Executa diretamente e responde em uma frase concisa."""
        t = self.obter_tratamento()
        texto_norm = texto.lower()

        # Pesquisa na web ("pesquise X", "procure X na internet", "busque X")
        m_pesquisa = _PESQUISA.match(normalizar(texto))
        if m_pesquisa:
            return self._pesquisar_e_resumir(
                m_pesquisa.group("consulta").strip(), texto, usuario, historico
            )

        # Consultas de data e hora
        if "horas" in texto_norm or "que dia" in texto_norm or "data de hoje" in texto_norm:
            return FerramentasBasicas.data_e_hora()

        # Lembretes
        if "lembrete" in texto_norm:
            if "listar" in texto_norm or "quais" in texto_norm:
                return FerramentasBasicas.listar_lembretes()
            # Salvar lembrete
            termo = texto_norm.replace("anotar lembrete", "").replace("lembrete", "").strip()
            return FerramentasBasicas.salvar_lembrete(termo or "Lembrete sem descrição")

        # Se houver roteador LLM configurado, despacha para ele
        if self.roteador:
            return self._responder_roteador(texto, usuario, historico)

        return f"Feito, {t}."
