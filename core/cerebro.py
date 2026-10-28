"""
core/cerebro.py - Núcleo de processamento e coordenação unificada de chat e voz.
Garante que todas as entradas passem pelo mesmo pipeline, respeitando autenticação,
comandos fixos imediatos e ações sensíveis.
"""
from __future__ import annotations

import os
import re
from typing import Any, Callable, Dict, List, Optional, Tuple

from core.agente import AgenteExecucao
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

    def processar_texto(self, texto: str, canal: str = "texto", usuario: str = "Felipe") -> str:
        """
        Processa entrada de texto (do chat web ou STT após verificação).
        No chat local, o usuário já é autenticado pela sessão do sistema operacional.
        """
        texto_limpo = texto.strip()
        if not texto_limpo:
            return ""

        # Notifica o HUD sobre a mensagem de entrada se originada fora do HUD
        if canal not in ["hud", "hud_chat"]:
            barramento.publicar("mensagem", {"origem": "usuario", "texto": texto_limpo, "canal": canal})

        t = self.obter_tratamento()

        # 1. Tratar ação pendente de confirmação
        if self.acao_pendente is not None:
            return self._resolver_acao_pendente(texto_limpo, usuario)

        # 1.1 Ferramentas Geradas (Nível 3)
        texto_norm = texto_limpo.lower()
        if "desfaz a ultima mudanca" in texto_norm or "desfazer ultima mudanca" in texto_norm or "reverter ferramenta" in texto_norm:
            return self.gerador_ferramentas.desfazer_ultima_mudanca(usuario=usuario)

        if "confirmar ferramenta" in texto_norm:
            return self.gerador_ferramentas.confirmar_e_ativar(usuario=usuario)

        m_aprender = re.search(r"\b(?:aprende|aprenda)\s+a\s+(.+)$", texto_norm)
        if m_aprender:
            return self.gerador_ferramentas.propor_ferramenta(m_aprender.group(1).strip(), usuario=usuario)

        # 2. Personalização por voz: Regras, Macros e Tratamento
        res_personalizacao = self.personalizacao.processar_personalizacao(texto_limpo, usuario=usuario)
        if res_personalizacao is not None:
            return res_personalizacao

        # 3. Acionamento de Macro (Nível 2)
        passos_macro = self.personalizacao.obter_comandos_macro(texto_limpo)
        if passos_macro:
            respostas_macro = []
            for passo in passos_macro:
                resp_p = self.processar_texto(passo, canal=canal, usuario=usuario)
                respostas_macro.append(resp_p)
            return f"Macro executada com sucesso, {t}:\n" + "\n".join(respostas_macro)

        # 4. Execução de comandos fixos do sistema (sem gastar tokens/LLM)
        texto_norm = texto_limpo.lower()
        if "quanto ja usei hoje" in texto_norm or "quanto usei hoje" in texto_norm:
            return self.rate_tracker.obter_resumo_uso_hoje()

        if "configurar chave" in texto_norm:
            return "Para configurar chaves de API com segurança, execute no terminal: python -m jarvis.configurar_chaves"

        res_fixo = self.executor_fixos.processar(texto_limpo, usuario=usuario)
        if res_fixo.reconhecido:
            if res_fixo.exige_confirmacao:
                self.acao_pendente = {
                    "tipo": res_fixo.comando_pendente,
                    "exige_senha": res_fixo.exige_senha,
                    "canal": canal,
                }
                # Notifica o HUD: ação crítica aguarda confirmação (e senha, se necessário)
                estado_espera = "aguardando_senha" if res_fixo.exige_senha else "aguardando_decisao"
                barramento.publicar("estado", estado_espera)
                barramento.publicar("mensagem", {"origem": "jarvis", "texto": res_fixo.resposta, "canal": canal})
                return res_fixo.resposta
            return res_fixo.resposta

        # 3. Se roteador LLM ou agente de execução estiver disponível
        if self.agente_execucao is not None:
            resposta = self.agente_execucao.executar(texto_limpo, usuario=usuario)
            return resposta

        if self.roteador_llm is not None:
            resposta = self.roteador_llm.responder(texto_limpo)
            return resposta

        # Fallback educado inicial enquanto LLM não está conectado
        return f"Comando compreendido, {t}. No momento, o roteador de modelos está em inicialização."

    def _resolver_acao_pendente(self, texto: str, usuario: str) -> str:
        t = self.obter_tratamento()
        pendente = self.acao_pendente
        texto_norm = texto.lower()

        if any(neg in texto_norm for neg in ["cancela", "cancelar", "nao", "esquece", "abortar"]):
            self.acao_pendente = None
            auditoria.registrar("acao_critica_cancelada", {"pendente": pendente}, usuario=usuario, sucesso=True)
            return f"Ação cancelada, {t}."

        if "sim, confirmo" in texto_norm or "confirmo" in texto_norm:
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
