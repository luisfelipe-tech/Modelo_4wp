"""
voz/stt.py - Reconhecimento de fala (STT) com faster-whisper local (lazy-load)
e opção via API Groq Whisper com economia de RAM.
"""
from __future__ import annotations

import io
import os
import time
import wave
from pathlib import Path
from typing import Any, Callable, Optional

import numpy as np
import requests

from core.config_loader import ConfigManager

PROJETO_DIR = Path(__file__).resolve().parent.parent

_avisos_dados: set = set()


def _avisar_uma_vez(chave: str, mensagem: str) -> None:
    """Mostra o erro no terminal uma única vez (evita inundar o log a cada fala)."""
    if chave not in _avisos_dados:
        _avisos_dados.add(chave)
        print(f"[Jarvis][STT] {mensagem}")


class TranscritorVoz:
    """Gerencia a transcrição de áudio para texto em português."""

    def __init__(
        self,
        config_mgr: Optional[ConfigManager] = None,
        transcritor_custom: Optional[Callable[[np.ndarray], str]] = None,
    ):
        self.config_mgr = config_mgr or ConfigManager()
        self._custom = transcritor_custom
        self._whisper_model = None
        self._whisper_falhou = False
        self.ultima_latencia_ms: Optional[float] = None
        self._motor_nome: Optional[str] = None
        self._ultimo_status_hud: Optional[str] = None

    def _obter_groq_key(self) -> Optional[str]:
        env_file = PROJETO_DIR / ".env"
        if env_file.exists():
            from dotenv import dotenv_values
            return dotenv_values(env_file).get("GROQ_API_KEY") or os.environ.get("GROQ_API_KEY")
        return os.environ.get("GROQ_API_KEY")

    def _carregar_whisper_local(self):
        """Lazy loading do faster-whisper para não consumir memória antes da hora."""
        if self._whisper_model is None and not self._whisper_falhou:
            try:
                from faster_whisper import WhisperModel
                cfg = self.config_mgr.obter_voz()
                tamanho = cfg.get("stt_modelo", "base")
                self._whisper_model = WhisperModel(tamanho, device="cpu", compute_type="int8")
                self._motor_nome = f"faster-whisper ({tamanho})"
            except Exception as e:
                # Antes o erro sumia e o Jarvis simplesmente "não ouvia". Agora ele avisa o motivo.
                self._whisper_model = None
                self._whisper_falhou = True
                _avisar_uma_vez(
                    "whisper",
                    f"faster-whisper indisponível ({type(e).__name__}: {e}). "
                    "Instale com: .venv/bin/pip install faster-whisper  "
                    "(ou defina GROQ_API_KEY no .env para transcrever pela nuvem).",
                )

    def liberar_memoria(self):
        """Libera o modelo da RAM quando ocioso."""
        if self._whisper_model is not None:
            del self._whisper_model
            self._whisper_model = None
            import gc
            gc.collect()

    def _audio_para_wav_bytes(self, audio: np.ndarray, sr: int = 16000) -> bytes:
        """Converte array numpy float32 em arquivo wav em memória."""
        buf = io.BytesIO()
        audio_int16 = (np.clip(audio, -1.0, 1.0) * 32767).astype(np.int16)
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            wf.writeframes(audio_int16.tobytes())
        return buf.getvalue()

    def transcrever_groq(self, audio: np.ndarray, key: str) -> Optional[str]:
        """Usa a API do Groq Whisper (whisper-large-v3) ultrarrápida."""
        try:
            wav_bytes = self._audio_para_wav_bytes(audio)
            files = {"file": ("audio.wav", wav_bytes, "audio/wav")}
            data = {"model": "whisper-large-v3", "language": "pt"}
            headers = {"Authorization": f"Bearer {key}"}
            res = requests.post(
                "https://api.groq.com/openai/v1/audio/transcriptions",
                headers=headers,
                files=files,
                data=data,
                timeout=10.0,
            )
            if res.status_code == 200:
                return res.json().get("text", "").strip()
            _avisar_uma_vez("groq_http", f"Groq respondeu HTTP {res.status_code}; usando o Whisper local.")
        except Exception as e:
            _avisar_uma_vez("groq_erro", f"Falha ao falar com o Groq ({type(e).__name__}: {e}); usando o Whisper local.")
        return None

    def transcrever(self, audio: np.ndarray) -> str:
        """Transcreve o áudio para texto em português."""
        inicio = time.perf_counter()
        try:
            texto = self._transcrever(audio)
            if self._custom:
                self._motor_nome = "transcritor personalizado"
            disponivel = bool(texto) or self._custom is not None or self._whisper_model is not None
            status = "pronto" if disponivel else "indisponivel"
            if status != self._ultimo_status_hud:
                from core.eventos import barramento
                barramento.publicar("stt_status", {
                    "status": status,
                    "motor": self._motor_nome or "nenhum",
                })
                self._ultimo_status_hud = status
            return texto
        finally:
            self.ultima_latencia_ms = (time.perf_counter() - inicio) * 1000.0

    def _transcrever(self, audio: np.ndarray) -> str:
        """Executa o motor de transcrição; `transcrever` mede sua duração real."""
        if self._custom:
            return self._custom(audio)

        # Se áudio vazio ou silencioso
        if len(audio) == 0:
            return ""

        # 1. Tenta Groq se houver chave (mais rápido e alivia a CPU)
        groq_key = self._obter_groq_key()
        if groq_key:
            res_groq = self.transcrever_groq(audio, groq_key)
            if res_groq:
                self._motor_nome = "Groq Whisper"
                return res_groq

        # 2. Local com faster-whisper
        self._carregar_whisper_local()
        if self._whisper_model is not None:
            try:
                segmentos, _ = self._whisper_model.transcribe(
                    audio, language="pt", beam_size=1, vad_filter=True
                )
                return " ".join(s.text for s in segmentos).strip()
            except Exception as e:
                _avisar_uma_vez("whisper_transcricao", f"Erro ao transcrever ({type(e).__name__}: {e}).")
        else:
            _avisar_uma_vez(
                "sem_motor",
                "Nenhum motor de transcrição disponível: não há faster-whisper nem GROQ_API_KEY.",
            )

        return ""
