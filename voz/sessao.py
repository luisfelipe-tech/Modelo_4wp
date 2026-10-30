"""
voz/sessao.py - Gerenciador completo de sessão de voz, máquina de estados,
modo conversa, saudação por horário e autenticação contínua.
"""
from __future__ import annotations

import os
import inspect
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
from core.memoria import memoria_persistencia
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

TEMPO_MAXIMO_TTS_SESSAO_S = 30.0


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
        try:
            self.cerebro.sessao_voz = self
        except Exception:
            pass

        self.detector = detector or DetectorWakeWord(
            self.config_mgr, transcritor_rapido=self.transcritor.transcrever
        )

        # Estados: "ouvindo", "mudo", "processando", "em conversa", "aguardando senha"
        self.estado: str = "ouvindo"
        cfg_voz_inicio = self.config_mgr.obter_voz() or {}
        self.em_modo_conversa: bool = cfg_voz_inicio.get("modo_conversa_inicio") is True
        barramento.publicar("modo_voz", {"conversa_continua": self.em_modo_conversa})
        self.ultimo_comando_ts: float = 0.0
        self.ultima_sessao_ts: float = 0.0
        self._fim_fala_perf_counter: Optional[float] = None

        self._thread_escuta: Optional[threading.Thread] = None
        self._rodando: bool = False
        self._captura_microfone_ativa = False
        self._reproducao_tts_confirmada = False
        self._tts_da_sessao_ativo = False
        self._ultimo_log_audio = 0.0
        self._memoria_conversas = memoria_persistencia
        try:
            conversas = self._memoria_conversas.listar_conversas(limite=1)
            conversa = conversas[0] if conversas else self._memoria_conversas.criar_conversa()
            self._conversa_atual_id = int(conversa["id"])
        except Exception:
            self._conversa_atual_id = None

    def _obter_contexto_conversa(self) -> List[Dict[str, str]]:
        if self._conversa_atual_id is None:
            return []
        try:
            return self._memoria_conversas.obter_mensagens(
                self._conversa_atual_id, limite=12
            )
        except Exception:
            return []

    def _salvar_mensagem_conversa(self, papel: str, texto: str) -> None:
        if self._conversa_atual_id is None or not texto or not texto.strip():
            return
        try:
            self._memoria_conversas.adicionar_mensagem(
                self._conversa_atual_id, papel, texto
            )
        except Exception as e:
            print(f"[Jarvis] Não consegui persistir a conversa ({type(e).__name__}).")

    @staticmethod
    def _debug_audio(mensagem: str) -> None:
        if os.environ.get("JARVIS_DEBUG_AUDIO") == "1":
            import sys
            print(f"[Jarvis][audio] {mensagem}", file=sys.stderr, flush=True)

    def _limpar_estado_tts_preso(self) -> None:
        """Interrompe e limpa marcadores internos se a reprodução exceder o limite."""
        try:
            self.sintetizador.interromper(forcar=True)
        except Exception:
            pass
        tocador = getattr(self.sintetizador, "tocador", None)
        if tocador is not None:
            reproducao = getattr(tocador, "_reproducao_ativa", None)
            if hasattr(reproducao, "clear"):
                reproducao.clear()
            if hasattr(tocador, "_interrupcao_protegida"):
                tocador._interrupcao_protegida = False
        falas = getattr(self.sintetizador, "_falas_em_andamento", None)
        if hasattr(falas, "clear"):
            falas.clear()
        if hasattr(self.sintetizador, "_fala_protegida"):
            self.sintetizador._fala_protegida = False
        self._tts_da_sessao_ativo = False

    def obter_periodo_do_dia(self) -> str:
        h = datetime.now().hour
        if h < 12:
            return "manha"
        elif h < 18:
            return "tarde"
        return "noite"

    def definir_estado(self, novo_estado: str) -> None:
        self.estado = novo_estado
        if novo_estado not in {"fala", "falando"}:
            self._reproducao_tts_confirmada = False
        mapeamento = {
            "repouso": "espera",
            "espera": "espera",
            "escuta": "ouvindo",
            "ouvindo": "ouvindo",
            "mudo": "mudo",
            "transcricao": "transcricao",
            "transcrevendo": "transcricao",
            "processando": "pensando",
            "processamento": "pensando",
            "pensando": "pensando",
            "execucao": "execucao",
            "executando": "execucao",
            "fala": "falando",
            "falando": "falando",
            "em conversa": "ouvindo",
            "aguardando senha": "aguardando_senha",
            "aguardando_senha": "aguardando_senha",
            "aguardando_decisao": "aguardando_decisao",
            "autenticando": "autenticando",
            "erro": "erro",
        }
        estado_visual = mapeamento.get(novo_estado, novo_estado)
        if estado_visual == "ouvindo" and not self._captura_microfone_ativa:
            estado_visual = "espera"
        if estado_visual == "falando" and not self._reproducao_tts_confirmada:
            estado_visual = "pensando"
        barramento.publicar("estado", estado_visual)

    def _publicar_estado_captura(self) -> None:
        """Atualiza o HUD quando a captura real abre ou fecha."""
        estado = self.estado
        if estado in {"ouvindo", "escuta", "em conversa"}:
            barramento.publicar("estado", "ouvindo" if self._captura_microfone_ativa else "espera")

    def _interromper_fala_por_entrada(self, motivo: str) -> bool:
        """Para TTS ativo em resposta à fala detectada pelo microfone."""
        if getattr(self.sintetizador, "interromper", None) is None:
            return False
        interrompida = self.sintetizador.interromper() is True
        if interrompida:
            barramento.publicar("interrompido", {"origem": "microfone", "motivo": motivo, "fala": True})
            barramento.publicar("nivel_voz_jarvis", 0.0)
            self.definir_estado("ouvindo")
        return interrompida

    def _iniciar_requisicao_voz(self) -> Optional[threading.Event]:
        iniciar = getattr(type(self.cerebro), "iniciar_requisicao", None)
        if not callable(iniciar):
            return None
        token, anterior_cancelada = self.cerebro.iniciar_requisicao()
        fala_interrompida = self.sintetizador.interromper() is True
        if anterior_cancelada or fala_interrompida:
            barramento.publicar("interrompido", {
                "origem": "microfone",
                "requisicao": anterior_cancelada,
                "fala": fala_interrompida,
            })
            if fala_interrompida:
                barramento.publicar("nivel_voz_jarvis", 0.0)
            self.definir_estado("ouvindo")
        return token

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

    def _avisar_microfone(self, e: Exception) -> None:
        """Mostra a falha do microfone uma vez, em vez de fingir que só havia silêncio."""
        barramento.publicar("microfone_status", {"status": "erro", "mensagem": str(e)})
        if not getattr(self, "_aviso_mic_dado", False):
            self._aviso_mic_dado = True
            print(f"[Jarvis] Não consegui usar o microfone ({type(e).__name__}: {e}). "
                  "Confira o dispositivo de entrada (pavucontrol) e a permissão de áudio.")

    def _ouvir_segundos(self, segundos: float) -> np.ndarray:
        """Grava áudio do microfone por N segundos."""
        try:
            import sounddevice as sd
            self._captura_microfone_ativa = True
            barramento.publicar("microfone_status", {"status": "conectado"})
            self._publicar_estado_captura()
            audio = sd.rec(int(segundos * SR), samplerate=SR, channels=1, dtype="float32")
            sd.wait()
            return audio[:, 0]
        except Exception as e:
            self._avisar_microfone(e)
            return np.zeros(int(segundos * SR), dtype=np.float32)
        finally:
            self._captura_microfone_ativa = False
            self._publicar_estado_captura()

    def _ouvir_ate_silencio(
        self,
        max_s: float = 10.0,
        silencio_s: float = 1.0,
        espera_inicio_s: float = 4.0,
        limiar: Optional[float] = None,
    ) -> np.ndarray:
        """
        Grava até a pessoa terminar de falar com buffer de pré-roll (0.4s)
        para preservar o início da fala sem corte de sílabas.
        Envia nível de amplitude em tempo real para o HUD.
        """
        from collections import deque
        self._fim_fala_perf_counter = None
        if limiar is None:
            cfg_voz = self.config_mgr.obter_voz() or {}
            limiar = float(cfg_voz.get("limiar_silencio", 0.0035))

        try:
            import sounddevice as sd
        except Exception as e:
            self._avisar_microfone(e)
            return self._ouvir_segundos(min(max_s, 5.0))

        bloco = int(0.1 * SR)
        pre_roll: deque = deque(maxlen=4)
        blocos: list = []
        falou, mudo_s, total_s = False, 0.0, 0.0
        inicio_tts_preso: Optional[float] = None

        try:
            with sd.InputStream(samplerate=SR, channels=1, dtype="float32", blocksize=bloco) as fluxo:
                self._captura_microfone_ativa = True
                barramento.publicar("microfone_status", {"status": "conectado"})
                self._publicar_estado_captura()
                while (total_s < max_s and self._rodando_ou_manual()
                       and (max_s != float("inf") or self.em_modo_conversa)):
                    dados, _ = fluxo.read(bloco)
                    b = np.asarray(dados[:, 0], dtype=np.float32).copy()
                    total_s += 0.1
                    rms = float(np.sqrt(np.mean(b ** 2)))
                    barramento.publicar("nivel_voz_usuario", min(1.0, rms * 4.0))

                    tocando = getattr(self.sintetizador, "esta_tocando", False) is True
                    if tocando and inicio_tts_preso is None:
                        inicio_tts_preso = time.monotonic()
                    if tocando and inicio_tts_preso is not None and time.monotonic() - inicio_tts_preso >= TEMPO_MAXIMO_TTS_SESSAO_S:
                        print("[Jarvis] Aviso: timeout de descarte TTS; limpando estado e retomando captura.")
                        self._limpar_estado_tts_preso()
                        tocando = False
                        inicio_tts_preso = None
                    if not tocando:
                        inicio_tts_preso = None
                    if tocando:
                        if self._tts_da_sessao_ativo:
                            pre_roll.clear()
                            blocos.clear()
                            falou, mudo_s = False, 0.0
                            if time.monotonic() - self._ultimo_log_audio >= 1.0:
                                self._debug_audio(
                                    f"estado={self.estado} rms={rms:.6f} limiar={limiar:.6f} "
                                    f"esta_tocando=True _tts_da_sessao_ativo=True "
                                    f"_captura_microfone_ativa={self._captura_microfone_ativa} "
                                    f"buffer_fala={sum(len(x) for x in blocos)} descarte=tts_da_sessao_ativo"
                                )
                                self._ultimo_log_audio = time.monotonic()
                            continue
                        if rms > limiar:
                            self._interromper_fala_por_entrada("voz_detectada")

                    agora = time.monotonic()
                    if agora - self._ultimo_log_audio >= 1.0:
                        tocando = getattr(self.sintetizador, "esta_tocando", False) is True
                        self._debug_audio(
                            f"estado={self.estado} rms={rms:.6f} limiar={limiar:.6f} "
                            f"esta_tocando={tocando} _tts_da_sessao_ativo={self._tts_da_sessao_ativo} "
                            f"_captura_microfone_ativa={self._captura_microfone_ativa} "
                            f"buffer_fala={sum(len(x) for x in blocos)} descarte=nenhum"
                        )
                        self._ultimo_log_audio = agora

                    if not falou:
                        pre_roll.append(b)
                        if rms > limiar:
                            falou = True
                            mudo_s = 0.0
                            blocos.extend(list(pre_roll))
                        elif total_s >= espera_inicio_s:
                            break
                    else:
                        blocos.append(b)
                        if rms > limiar:
                            mudo_s = 0.0
                        else:
                            mudo_s += 0.1
                            if mudo_s >= silencio_s:
                                self._fim_fala_perf_counter = time.perf_counter()
                                break
                self._captura_microfone_ativa = False
                self._publicar_estado_captura()
        except Exception as e:
            self._captura_microfone_ativa = False
            self._publicar_estado_captura()
            self._avisar_microfone(e)
            return np.zeros(int(1.0 * SR), dtype=np.float32)
        finally:
            self._captura_microfone_ativa = False
            self._publicar_estado_captura()

        return np.concatenate(blocos) if blocos else np.zeros(0, dtype=np.float32)

    def testar_microfone(self, segundos: float = 2.0) -> Dict[str, Any]:
        """Grava uma amostra do microfone e avalia amplitude e saúde da captura."""
        try:
            import sounddevice as sd
            audio = sd.rec(int(segundos * SR), samplerate=SR, channels=1, dtype="float32")
            sd.wait()
            dados = audio[:, 0]
            rms = float(np.sqrt(np.mean(dados**2)))
            pico = float(np.max(np.abs(dados)))
            status = "excelente" if rms > 0.01 else ("adequado" if rms > 0.002 else "baixo_ou_silencio")
            return {
                "sucesso": True,
                "rms": round(rms, 5),
                "pico": round(pico, 4),
                "status": status,
                "mensagem": f"Microfone ativo. RMS: {round(rms, 5)}, Nível de sinal: {status}.",
            }
        except Exception as e:
            return {"sucesso": False, "erro": str(e), "status": "indisponivel", "mensagem": f"Erro no microfone: {e}"}

    def testar_alto_falante(self) -> Dict[str, Any]:
        """Toca som de confirmação para validar alto-falantes."""
        try:
            self.sintetizador.falar_dinamico("Teste de alto-falante e sintetizador concluído com sucesso.", bloqueante=True)
            return {"sucesso": True, "mensagem": "Áudio reproduzido com sucesso."}
        except Exception as e:
            return {"sucesso": False, "erro": str(e), "mensagem": f"Erro na reprodução: {e}"}

    def _rodando_ou_manual(self) -> bool:
        """True se o loop está rodando ou se a sessão foi chamada direto (sem loop)."""
        return self._rodando or self._thread_escuta is None

    def processar_fala_usuario(
        self, audio: np.ndarray, texto_previamente_transcrito: Optional[str] = None
    ) -> str:
        token = self._iniciar_requisicao_voz()
        try:
            return self._processar_fala_usuario(audio, texto_previamente_transcrito, token)
        finally:
            if token is not None:
                self.cerebro.finalizar_requisicao(token)

    def _processar_fala_usuario(
        self,
        audio: np.ndarray,
        texto_previamente_transcrito: Optional[str],
        token_requisicao: Optional[threading.Event],
    ) -> str:
        """
        Processamento central de uma fala capturada:
        1. Transcreve (se necessário).
        2. Verifica comandos de controle de escuta ("para de ouvir").
        3. Autentica a voz via AutenticadorVoz.
        4. Executa no cérebro.
        """
        fim_fala = self._fim_fala_perf_counter
        self._fim_fala_perf_counter = None
        latencias: Dict[str, float] = {}
        transcricao_pronta: Optional[float] = None

        # Estado de transcrição
        if not texto_previamente_transcrito:
            self.definir_estado("transcricao")
            inicio_transcricao = time.perf_counter()
            self._debug_audio("entregando áudio ao STT")
            texto = self.transcritor.transcrever(audio)
            if not texto or not texto.strip():
                self._debug_audio("STT devolveu texto vazio")
            transcricao_pronta = time.perf_counter()
            duracao_stt = getattr(self.transcritor, "ultima_latencia_ms", None)
            if not isinstance(duracao_stt, (int, float)):
                duracao_stt = (transcricao_pronta - inicio_transcricao) * 1000.0
            latencias["transcricao_ms"] = round(
                float(duracao_stt), 2
            )
            if fim_fala is not None:
                latencias["fim_fala_ate_transcricao_ms"] = round(
                    (transcricao_pronta - fim_fala) * 1000.0, 2
                )
        else:
            texto = texto_previamente_transcrito

        if token_requisicao is not None and token_requisicao.is_set():
            return ""

        if not texto or not texto.strip():
            if latencias:
                barramento.publicar("latencia", latencias)
            self.definir_estado("em conversa" if self.em_modo_conversa else "espera")
            return ""

        # Notifica nível de amplitude do microfone ao HUD
        if len(audio) > 0:
            rms = float(np.sqrt(np.mean(audio**2)))
            barramento.publicar("nivel_voz_usuario", min(1.0, rms * 4.0))

        texto_norm = texto.lower().strip()
        t = self.cerebro.obter_tratamento()

        def registrar_turno_local(resposta: str) -> str:
            self._salvar_mensagem_conversa("usuario", texto)
            self._salvar_mensagem_conversa("assistente", resposta)
            return resposta

        # Publica mensagem no chat do HUD
        barramento.publicar("mensagem", {"origem": "usuario", "texto": texto, "canal": "voz"})

        # Se estiver em modo mudo, apenas comandos para voltar a ouvir são processados
        if self.estado == "mudo":
            if any(p in texto_norm for p in ["volta a ouvir", "volte a ouvir", "desmutar", "reativar escuta"]):
                self.definir_estado("ouvindo")
                msg = f"Escuta reativada, {t}."
                self.sintetizador.falar_dinamico(msg)
                return registrar_turno_local(msg)
            return ""

        # Comandos de controle de escuta
        if any(p in texto_norm for p in ["para de ouvir", "pare de ouvir", "modo mudo"]):
            self.em_modo_conversa = False
            barramento.publicar("modo_voz", {"conversa_continua": False})
            self.definir_estado("mudo")
            msg = f"Microfone pausado, {t}. Retome via chat ou atalho."
            self.sintetizador.falar_dinamico(msg)
            return registrar_turno_local(msg)

        if any(p in texto_norm for p in ["volta a ouvir", "volte a ouvir", "desmutar"]):
            self.definir_estado("ouvindo")
            msg = f"Escuta reativada, {t}."
            self.sintetizador.falar_dinamico(msg)
            return registrar_turno_local(msg)

        # Verificação de encerramento do modo conversa
        if self.em_modo_conversa and any(d in texto_norm for d in FRASES_DISPENSA):
            self.em_modo_conversa = False
            barramento.publicar("modo_voz", {"conversa_continua": False})
            self.definir_estado("ouvindo")
            self.sintetizador.falar_despedida()
            return registrar_turno_local("Às ordens, senhor.")

        # Re-cadastro de voz por comando falado
        if "refaca o meu cadastro de voz" in texto_norm or "recadastrar voz" in texto_norm:
            self.definir_estado("aguardando senha")
            res_auth = self.autenticador.autenticar(audio, acao_critica=True)
            if res_auth.autenticado:
                self.autenticador.resetar()
                self.autenticador.cadastrar()
                self.definir_estado("ouvindo")
                return registrar_turno_local(f"Cadastro de voz renovado com sucesso, {t}.")
            self.definir_estado("ouvindo")
            return registrar_turno_local(f"Não foi possível redefinir o cadastro sem confirmação de senha, {t}.")

        # AUTENTICAÇÃO BIOMÉTRICA DE VOZ (conforme Seção 4)
        usuario_ativo = "Felipe"
        if self.autenticador and self.autenticador.existe_perfil():
            res_auth = self.autenticador.autenticar(audio)
            auditoria.registrar(
                "autenticacao_voz",
                {"motivo": res_auth.motivo, "metodo": res_auth.metodo, "score": res_auth.score},
                usuario=res_auth.usuario or "Felipe",
                sucesso=res_auth.autenticado,
            )

            if not res_auth.autenticado:
                if latencias:
                    barramento.publicar("latencia", latencias)
                self.definir_estado("ouvindo")
                return "Acesso não autorizado."
            usuario_ativo = res_auth.usuario or "Felipe"

        if token_requisicao is not None and token_requisicao.is_set():
            return ""

        # Executa no cérebro
        contexto_conversa = self._obter_contexto_conversa()
        self._salvar_mensagem_conversa("usuario", texto)
        self.definir_estado("pensando")
        inicio_cerebro = time.perf_counter()
        processar_texto = self.cerebro.processar_texto
        argumentos: Dict[str, Any] = {"canal": "voz", "usuario": usuario_ativo}
        try:
            parametros = inspect.signature(processar_texto).parameters
            aceita_kwargs = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in parametros.values())
            if "contexto_conversa" in parametros or aceita_kwargs:
                argumentos["contexto_conversa"] = contexto_conversa
            if token_requisicao is not None and ("cancelamento" in parametros or aceita_kwargs):
                argumentos["cancelamento"] = token_requisicao
        except (TypeError, ValueError):
            if token_requisicao is not None:
                argumentos["cancelamento"] = token_requisicao
        resposta = processar_texto(texto, **argumentos)
        if token_requisicao is not None and token_requisicao.is_set():
            return ""
        self._salvar_mensagem_conversa("assistente", resposta)
        resposta_pronta = time.perf_counter()
        latencias["cerebro_ms"] = round((resposta_pronta - inicio_cerebro) * 1000.0, 2)
        if transcricao_pronta is not None:
            latencias["transcricao_ate_resposta_ms"] = round(
                (resposta_pronta - transcricao_pronta) * 1000.0, 2
            )
        inicio_tts_anterior = getattr(
            getattr(self.sintetizador, "tocador", None), "ultimo_inicio_reproducao", None
        )
        self._tts_da_sessao_ativo = True
        try:
            self.sintetizador.falar_dinamico(
                resposta, bloqueante=False, cancelamento=token_requisicao
            )
            inicio_tts = getattr(
                getattr(self.sintetizador, "tocador", None),
                "ultimo_inicio_reproducao", None,
            )
            self._reproducao_tts_confirmada = (
                isinstance(inicio_tts, (int, float))
                and inicio_tts != inicio_tts_anterior
            )
            if self._reproducao_tts_confirmada:
                self.definir_estado("falando")
            if isinstance(inicio_tts, (int, float)):
                latencias["resposta_ate_inicio_tts_ms"] = round(
                    (inicio_tts - resposta_pronta) * 1000.0, 2
                )
                if fim_fala is not None:
                    latencias["fim_fala_ate_inicio_tts_ms"] = round(
                        (inicio_tts - fim_fala) * 1000.0, 2
                    )
            if latencias:
                barramento.publicar("latencia", latencias)

            # Aguarda o fim da fala para retomar a captura sem transcrever a própria voz.
            inicio_espera_tts = time.monotonic()
            while getattr(self.sintetizador, "esta_tocando", False) is True:
                if token_requisicao is not None and token_requisicao.is_set():
                    break
                if time.monotonic() - inicio_espera_tts >= TEMPO_MAXIMO_TTS_SESSAO_S:
                    print("[Jarvis] Aviso: timeout aguardando TTS; limpando estado e retomando captura.")
                    self._limpar_estado_tts_preso()
                    break
                time.sleep(0.02)
        finally:
            self._tts_da_sessao_ativo = False

        self.ultimo_comando_ts = self.relogio()
        self.definir_estado("em conversa" if self.em_modo_conversa else "espera")
        return resposta

    def lidar_com_ativacao_wake_word(
        self, comando_imediato: str = "", audio_ativacao: Optional[np.ndarray] = None
    ) -> None:
        """
        Trata o momento exato em que 'Jarvis' é detectado:
        1. Se for abertura de sessão (> 3h): toca saudação do período e liga modo conversa.
        2. Senão: responde 'Sim, senhor' imediatamente (< 300ms).
        3. Se houver comando na mesma frase, processa sem pedir repetição — verificando a voz
           com o áudio em que a frase foi dita (e não com 1,5 s de silêncio gravados depois).
        4. Se NÃO houver comando, escuta o que vem a seguir até a pessoa terminar de falar.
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
        self._interromper_fala_por_entrada("wake_word")
        periodo = self.obter_periodo_do_dia()

        sessao_nova = self.verificar_abertura_sessao()
        if sessao_nova:
            self.sintetizador.falar_saudacao_periodo(periodo)
            self.em_modo_conversa = True
            self.definir_estado("em conversa")
        else:
            # Aguarda a confirmação terminar para o microfone não captar a própria voz.
            self.sintetizador.falar_sim_senhor_instantaneo(bloqueante=True)
            self.definir_estado("ouvindo")

        # Qualquer ativação explícita inicia conversa contínua, não apenas a saudação inicial.
        self.em_modo_conversa = True
        barramento.publicar("modo_voz", {"conversa_continua": True})

        self.detector.retomar()

        if comando_imediato:
            if audio_ativacao is not None and len(audio_ativacao) > 0:
                audio_comando = audio_ativacao
            else:
                audio_comando = self._ouvir_segundos(1.5)
            self.processar_fala_usuario(audio_comando, texto_previamente_transcrito=comando_imediato)
            return

        # Na primeira saudação, o loop de conversa contínua começa a escutar
        # logo em seguida. Em ativações posteriores, capturamos a frase aqui.
        if sessao_nova:
            return

        # Mesmo com conversa contínua ativa, a ativação isolada deve capturar
        # imediatamente a frase seguinte, sem exigir uma segunda palavra de
        # ativação nem depender de outra volta do loop de escuta.
        audio_cmd = self._ouvir_ate_silencio(
            max_s=float("inf"), silencio_s=1.0, espera_inicio_s=5.0
        )
        if len(audio_cmd) > 0 and float(np.sqrt(np.mean(audio_cmd ** 2))) > 0.0035:
            self.processar_fala_usuario(audio_cmd)
        else:
            self.definir_estado("ouvindo")

    def iniciar_loop(self) -> None:
        """Loop de escuta contínua no terminal / microfone."""
        self._rodando = True
        print(f"[Jarvis] Escuta de voz ativa. Diga 'Jarvis' ou 'Está me ouvindo Jarvis' para ativar.")

        while self._rodando:
            try:
                self._executar_ciclo_escuta()
            except Exception as e:
                print(f"[Jarvis] Falha no ciclo de voz ({type(e).__name__}: {e}); retomando a escuta.")
                self._captura_microfone_ativa = False
                self._tts_da_sessao_ativo = False
                self._limpar_estado_tts_preso()
                self._publicar_estado_captura()
                time.sleep(0.25)

    def _executar_ciclo_escuta(self) -> None:
        if self.estado == "mudo":
            time.sleep(0.5)
            return

        if self.em_modo_conversa:
            # No modo conversa, ouve continuamente até uma fala terminar.
            audio_fala = self._ouvir_ate_silencio(
                max_s=float("inf"), silencio_s=1.0, espera_inicio_s=3.0
            )
            # O botão pode desligar a conversa enquanto o InputStream está
            # capturando; descarte qualquer trecho parcial ao voltar ao modo normal.
            if not self.em_modo_conversa:
                return
            if len(audio_fala) > 0:
                rms = float(np.sqrt(np.mean(audio_fala**2)))
                if rms > 0.004:
                    self.processar_fala_usuario(audio_fala)
            return

        # Modo normal (espera por wake word), limitado para nunca travar a sessão.
        inicio_espera_tts = time.monotonic()
        while self._rodando and getattr(self.sintetizador, "esta_tocando", False) is True:
            if time.monotonic() - inicio_espera_tts >= TEMPO_MAXIMO_TTS_SESSAO_S:
                print("[Jarvis] Aviso: timeout aguardando TTS no loop; limpando estado e retomando captura.")
                self._limpar_estado_tts_preso()
                break
            time.sleep(0.02)
        audio = self._ouvir_segundos(2.0)
        if not self._rodando or len(audio) == 0:
            return

        rms = float(np.sqrt(np.mean(audio**2)))
        if rms > 0.0035:
            barramento.publicar("nivel_voz_usuario", min(1.0, rms * 4.0))
            if getattr(self.sintetizador, "esta_tocando", False) is True:
                self._interromper_fala_por_entrada("voz_detectada")
            detectado, comando = self.detector.detectar_no_audio(audio)
            if detectado:
                self.lidar_com_ativacao_wake_word(comando_imediato=comando, audio_ativacao=audio)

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

    def iniciar_em_background(self, saudar: bool = True) -> None:
        if self._thread_escuta is None or not self._thread_escuta.is_alive():
            if saudar:
                threading.Thread(target=self._saudar_ao_iniciar, daemon=True).start()
            self._thread_escuta = threading.Thread(target=self.iniciar_loop, daemon=True)
            self._thread_escuta.start()

    def parar(self) -> None:
        self._rodando = False
        self._captura_microfone_ativa = False
        if getattr(self.sintetizador, "esta_tocando", False) is True:
            try:
                self.sintetizador.interromper(forcar=True)
            except Exception:
                pass
        thread = self._thread_escuta
        if thread is not None and thread is not threading.current_thread():
            # Aguarda o InputStream sair do bloco de leitura antes do teardown
            # do PortAudio feito pelo interpretador.
            thread.join(timeout=3.0)
            if not thread.is_alive():
                self._thread_escuta = None
