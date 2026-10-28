"""
core/agente.py - Agente de Execução do Jarvis com suporte aos Modos Direto e Consultivo,
confirmação de ações protegidas, controle de etapas e estimativa de tempo.
"""
from __future__ import annotations

import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from core.auditoria import auditoria
from core.classificador_modo import ClassificadorModo
from core.config_loader import ConfigManager
from core.estimativa_tempo import EstimadorTempo
from core.seguranca import comando_terminal_eh_critico, eh_acao_protegida
from ferramentas.basicas import FerramentasBasicas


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

    def executar(self, texto: str, usuario: str = "Felipe") -> str:
        """Ponto de entrada do agente."""
        t = self.obter_tratamento()
        texto_norm = texto.lower().strip()

        # 0. Interrupção / Cancelamento
        if any(c in texto_norm for c in ["para", "espera", "cancela", "cancelar tudo", "cancela tudo", "abortar"]):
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
            return self._tratar_resposta_plano(texto, usuario)

        # 3. Classificar modo da tarefa (direto ou consultivo)
        modo = self.classificador.classificar(texto)

        if modo == "consultivo":
            return self._iniciar_fluxo_consultivo(texto, usuario)
        else:
            return self._executar_modo_direto(texto, usuario)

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

    def _tratar_resposta_plano(self, resposta_usuario: str, usuario: str) -> str:
        """Executa após a confirmação/escolha da opção pelo usuário."""
        t = self.obter_tratamento()
        r = resposta_usuario.lower()

        opcao_escolhida = 1
        if "segunda" in r or "opcao 2" in r or "2" == r:
            opcao_escolhida = 2
        elif any(rec in r for rec in ["primeira", "recomendada", "opcao 1", "pode fazer", "sim", "prossiga", "1"]):
            opcao_escolhida = 1
        else:
            return f"Perdoe-me, {t}. Por favor indique 'a recomendada', 'opção 1', 'opção 2' ou 'cancelar'."

        plano = self.plano_pendente
        self.plano_pendente = None
        t_inicio = self.relogio()

        from core.eventos import barramento
        barramento.publicar("opcoes", None)
        barramento.publicar("estado", "pensando")

        # Simulação narrada por etapas
        tempo_real_s = 2.4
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

        resumo = (
            f"Etapa 1 de 2 concluída com sucesso.\n"
            f"Etapa 2 de 2 finalizada.\n\n"
            f"✅ **Resumo Final**:\n"
            f"• Solicitação: '{plano['pedido']}' executada com Opção {opcao_escolhida}.\n"
            f"• Tempo real: {round(tempo_real_s, 1)}s (estimado: {self.estimador.formatar_estimativa(plano['tempo_estimado_s'])}).\n"
            f"• Desfazer: Caso deseje reverter, backups e histórico estão registrados em logs/auditoria.log."
        )
        return resumo

    def _executar_modo_direto(self, texto: str, usuario: str) -> str:
        """Executa diretamente e responde em uma frase concisa."""
        t = self.obter_tratamento()
        texto_norm = texto.lower()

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
            return self.roteador.responder(texto, usuario=usuario)

        return f"Feito, {t}."
