"""
voz/sessao.py - Gerenciador completo de sessão de voz, máquina de estados,
modo conversa, saudação por horário e autenticação contínua.
"""
from __future__ import annotations

import os
import queue
import re
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np

from autenticacao_voz import AutenticadorVoz, ConfigAuth, ResultadoAuth, SR
from core.auditoria import auditoria
from core.cerebro import JarvisCerebro
from core.config_loader import ConfigManager
from core.eventos import barramento
from voz.stt import TranscritorVoz
from voz.tts import SintetizadorVoz
from voz.wake_word import DetectorWakeWord

FRASES_DISPENSA = [
    "e so isso",
    "so isso",
    "obrigado jarvis",
    "obrigado",
    "pode descansar",
    "dispensado",
    "ate logo",
    "tchau",
    "por enquanto e so",
]


class SessaoVoz:
    """Orquestrador da escuta ativa, estados de voz e autenticação biométrica."""

    def __init__(
        self,
        cerebro: Optional[JarvisCerebro] = None,
        config_mgr: Optional[ConfigManager] = None,
        autenticador: Optional[AutenticadorVoz] = None,
        sintetizador: Optional[SintetizadorVoz] = None,
        transcritor: Optional[TranscritorVoz] = None,
        detector: Optional[DetectorWakeWord] = None,
        relogio: Callable[[], float] = time.time,
    ):
        self.config_mgr = config_mgr or ConfigManager()
        self.sintetizador = sintetizador or SintetizadorVoz(self.config_mgr)
        self.transcritor = transcritor or TranscritorVoz(self.config_mgr)
        self.relogio = relogio

        # Autenticador de voz existente
        if autenticador:
            self.autenticador = autenticador
        else:
            cfg_auth = ConfigAuth(senha_em_acoes_criticas=True)
            self.autenticador = AutenticadorVoz(
                falar=lambda t: self.sintetizador.falar_dinamico(t, bloqueante=True),
                ouvir=self._ouvir_segundos,
                transcrever=self.transcritor.transcrever,
                config=cfg_auth,
                relogio=self.relogio,
            )

        self.cerebro = cerebro or JarvisCerebro(
            config_mgr=self.config_mgr,
            transcritor=self.transcritor,
            sintetizador=self.sintetizador,
            autenticador=self.autenticador,
        )

        self.detector = detector or DetectorWakeWord(
            self.config_mgr, transcritor_rapido=self.transcritor.transcrever
        )

        # Estados: "ouvindo", "mudo", "processando", "em conversa", "aguardando senha"
        self.estado: str = "ouvindo"
        self.em_modo_conversa: bool = False
        self.ultimo_comando_ts: float = 0.0
        self.ultima_sessao_ts: float = 0.0

        self._thread_escuta: Optional[threading.Thread] = None
        self._rodando: bool = False

    def obter_periodo_do_dia(self) -> str:
        h = datetime.now().hour
        if h < 12:
            return "manha"
        elif h < 18:
            return "tarde"
        return "noite"

    def definir_estado(self, novo_estado: str) -> None:
        self.estado = novo_estado
        mapeamento = {
            "ouvindo": "ouvindo",
            "mudo": "mudo",
            "processando": "pensando",
            "em conversa": "ouvindo",
            "aguardando senha": "aguardando_senha",
            "autenticando": "autenticando",
        }
        barramento.publicar("estado", mapeamento.get(novo_estado, novo_estado))

    def verificar_abertura_sessao(self) -> bool:
        """
        Verifica se deve fazer a saudação de abertura do dia/longo período (> 3 horas).
        """
        agora = self.relogio()
        cfg_modo = self.config_mgr.obter_modo()
        intervalo_s = float(cfg_modo.get("intervalo_reabertura_h", 3.0)) * 3600.0

        if self.ultima_sessao_ts == 0.0 or (agora - self.ultima_sessao_ts) > intervalo_s:
            self.ultima_sessao_ts = agora
            return True
        return False

    def _ouvir_segundos(self, segundos: float) -> np.ndarray:
        """Grava áudio do microfone por N segundos."""
        try:
            import sounddevice as sd
            audio = sd.rec(int(segundos * SR), samplerate=SR, channels=1, dtype="float32")
            sd.wait()
            return audio[:, 0]
        except Exception:
            return np.zeros(int(segundos * SR), dtype=np.float32)

    def processar_fala_usuario(
        self, audio: np.ndarray, texto_previamente_transcrito: Optional[str] = None
    ) -> str:
        """
        Processamento central de uma fala capturada:
        1. Transcreve (se necessário).
        2. Verifica comandos de controle de escuta ("para de ouvir").
        3. Autentica a voz via AutenticadorVoz.
        4. Executa no cérebro.
        """
        texto = texto_previamente_transcrito or self.transcritor.transcrever(audio)
        if not texto or not texto.strip():
            self.definir_estado("em conversa" if self.em_modo_conversa else "ouvindo")
            return ""

        # Notifica nível de amplitude do microfone ao HUD
        if len(audio) > 0:
            rms = float(np.sqrt(np.mean(audio**2)))
            barramento.publicar("nivel_voz_usuario", min(1.0, rms * 4.0))

        texto_norm = texto.lower().strip()
        t = self.cerebro.obter_tratamento()

        # Publica mensagem no chat do HUD
        barramento.publicar("mensagem", {"origem": "usuario", "texto": texto, "canal": "voz"})

        # Se estiver em modo mudo, apenas comandos para voltar a ouvir são processados
        if self.estado == "mudo":
            if any(p in texto_norm for p in ["volta a ouvir", "volte a ouvir", "desmutar", "reativar escuta"]):
                self.definir_estado("ouvindo")
                msg = f"Escuta reativada, {t}."
                self.sintetizador.falar_dinamico(msg)
                return msg
            return ""

        # Comandos de controle de escuta
        if any(p in texto_norm for p in ["para de ouvir", "pare de ouvir", "modo mudo"]):
            self.definir_estado("mudo")
            msg = f"Microfone pausado, {t}. Retome via chat ou atalho."
            self.sintetizador.falar_dinamico(msg)
            return msg

        if any(p in texto_norm for p in ["volta a ouvir", "volte a ouvir", "desmutar"]):
            self.definir_estado("ouvindo")
            msg = f"Escuta reativada, {t}."
            self.sintetizador.falar_dinamico(msg)
            return msg

        # Verificação de encerramento do modo conversa
        if self.em_modo_conversa and any(d in texto_norm for d in FRASES_DISPENSA):
            self.em_modo_conversa = False
            self.definir_estado("ouvindo")
            self.sintetizador.falar_despedida()
            return "Às ordens, senhor."

        # Re-cadastro de voz por comando falado
        if "refaca o meu cadastro de voz" in texto_norm or "recadastrar voz" in texto_norm:
            self.definir_estado("aguardando senha")
            res_auth = self.autenticador.autenticar(audio, acao_critica=True)
            if res_auth.autenticado:
                self.autenticador.resetar()
                self.autenticador.cadastrar()
                self.definir_estado("ouvindo")
                return f"Cadastro de voz renovado com sucesso, {t}."
            self.definir_estado("ouvindo")
            return f"Não foi possível redefinir o cadastro sem confirmação de senha, {t}."

        # AUTENTICAÇÃO BIOMÉTRICA DE VOZ (conforme Seção 4)
        if not self.autenticador.existe_perfil():
            # Primeira execução: cadastro de voz
            self.definir_estado("aguardando senha")
            cadastrado = self.autenticador.cadastrar()
            if not cadastrado:
                self.definir_estado("ouvindo")
                return "Cadastro não concluído."

        res_auth = self.autenticador.autenticar(audio)
        auditoria.registrar(
            "autenticacao_voz",
            {"motivo": res_auth.motivo, "metodo": res_auth.metodo, "score": res_auth.score},
            usuario=res_auth.usuario or "Felipe",
            sucesso=res_auth.autenticado,
        )

        if not res_auth.autenticado:
            self.definir_estado("ouvindo")
            return "Acesso não autorizado."

        # Usuário autenticado -> executa no cérebro
        resposta = self.cerebro.processar_texto(
            texto, canal="voz", usuario=res_auth.usuario or "Felipe"
        )
        self.sintetizador.falar_dinamico(resposta, bloqueante=False)

        self.ultimo_comando_ts = self.relogio()
        self.definir_estado("em conversa" if self.em_modo_conversa else "ouvindo")
        return resposta

    def lidar_com_ativacao_wake_word(self, comando_imediato: str = "") -> None:
        """
        Trata o momento exato em que 'Jarvis' é detectado:
        1. Se for abertura de sessão (> 3h): toca saudação do período e liga modo conversa.
        2. Senão: responde 'Sim, senhor' imediatamente (< 300ms).
        3. Se houver comando imediato na mesma frase, processa sem pedir repetição.
        """
        barramento.publicar("estado", "ativacao")

        # Abre/mostra a interface se configurado
        try:
            cfg_iface = self.config_mgr.obter_interface()
            if cfg_iface.get("abrir_ao_ativar", True):
                barramento.publicar("janela", {"acao": "mostrar"})
        except Exception:
            pass

        self.detector.pausar()
        periodo = self.obter_periodo_do_dia()

        if self.verificar_abertura_sessao():
            self.sintetizador.falar_saudacao_periodo(periodo)
            self.em_modo_conversa = True
            self.definir_estado("em conversa")
        else:
            self.sintetizador.falar_sim_senhor_instantaneo()
            self.definir_estado("ouvindo")

        self.detector.retomar()

        if comando_imediato:
            # Processa o restante da frase sem pedir repetição!
            audio_comando = self._ouvir_segundos(1.5)
            self.processar_fala_usuario(audio_comando, texto_previamente_transcrito=comando_imediato)

    def iniciar_loop(self) -> None:
        """Loop de escuta contínua no terminal / microfone."""
        self._rodando = True
        print(f"[Jarvis] Escuta de voz ativa. Diga 'Jarvis' ou 'Está me ouvindo Jarvis' para ativar.")

        chunk_segundos = 2.0
        while self._rodando:
            if self.estado == "mudo":
                time.sleep(0.5)
                continue

            # Se estiver em modo conversa, verifica timeout de silêncio (2 min)
            if self.em_modo_conversa:
                silencio = self.relogio() - self.ultimo_comando_ts
                cfg_silencio = self.config_mgr.obter_modo().get("silencio_conversa_s", 120)
                if self.ultimo_comando_ts > 0 and silencio > cfg_silencio:
                    self.em_modo_conversa = False
                    self.definir_estado("ouvindo")
                    self.sintetizador.falar_despedida()
                    continue

                # No modo conversa, ouve continuamente as falas
                audio_fala = self._ouvir_segundos(3.0)
                if len(audio_fala) > 0:
                    rms = float(np.sqrt(np.mean(audio_fala**2)))
                    if rms > 0.015:
                        self.processar_fala_usuario(audio_fala)
                continue

            # Modo normal (espera por wake word)
            audio = self._ouvir_segundos(chunk_segundos)
            if not self._rodando:
                break

            if len(audio) > 0:
                rms = float(np.sqrt(np.mean(audio**2)))
                if rms > 0.01:
                    barramento.publicar("nivel_voz_usuario", min(1.0, rms * 4.0))
                    detectado, comando = self.detector.detectar_no_audio(audio)
                    if detectado:
                        self.lidar_com_ativacao_wake_word(comando_imediato=comando)

    def _saudar_ao_iniciar(self) -> None:
        """Fala a saudação de boas-vindas ao iniciar o sistema (uma vez por sessão/dia)."""
        import datetime
        from pathlib import Path
        time.sleep(2.0)

        flag_path = Path("/tmp/.jarvis_saudacao_boot")
        hoje = datetime.date.today().isoformat()

        if flag_path.exists():
            try:
                if flag_path.read_text(encoding="utf-8").strip() == hoje:
                    return
            except Exception:
                pass

        try:
            flag_path.write_text(hoje, encoding="utf-8")
        except Exception:
            pass

        periodo = self.obter_periodo_do_dia()
        barramento.publicar("estado", "ativacao")
        barramento.publicar("janela", {"acao": "mostrar"})
        self.sintetizador.falar_saudacao_periodo(periodo)
        barramento.publicar("estado", "espera")

    def iniciar_em_background(self) -> None:
        if self._thread_escuta is None or not self._thread_escuta.is_alive():
            threading.Thread(target=self._saudar_ao_iniciar, daemon=True).start()
            self._thread_escuta = threading.Thread(target=self.iniciar_loop, daemon=True)
            self._thread_escuta.start()

    def parar(self) -> None:
        self._rodando = False
