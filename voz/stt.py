"""
voz/stt.py - Reconhecimento de fala (STT) com faster-whisper local (lazy-load)
e opção via API Groq Whisper com economia de RAM.
"""
from __future__ import annotations

import io
import os
import wave
from pathlib import Path
from typing import Any, Callable, Optional

import numpy as np
import requests

from core.config_loader import ConfigManager

PROJETO_DIR = Path(__file__).resolve().parent.parent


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

    def _obter_groq_key(self) -> Optional[str]:
        env_file = PROJETO_DIR / ".env"
        if env_file.exists():
            from dotenv import dotenv_values
            return dotenv_values(env_file).get("GROQ_API_KEY") or os.environ.get("GROQ_API_KEY")
        return os.environ.get("GROQ_API_KEY")

    def _carregar_whisper_local(self):
        """Lazy loading do faster-whisper para não consumir memória antes da hora."""
        if self._whisper_model is None:
            try:
                from faster_whisper import WhisperModel
                cfg = self.config_mgr.obter_voz()
                tamanho = cfg.get("stt_modelo", "base")
                self._whisper_model = WhisperModel(tamanho, device="cpu", compute_type="int8")
            except Exception as e:
                # Caso faster-whisper ainda não tenha sido compilado/baixado
                self._whisper_model = None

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
        except Exception:
            pass
        return None

    def transcrever(self, audio: np.ndarray) -> str:
        """Transcreve o áudio para texto em português."""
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
                return res_groq

        # 2. Local com faster-whisper
        self._carregar_whisper_local()
        if self._whisper_model is not None:
            try:
                segmentos, _ = self._whisper_model.transcribe(
                    audio, language="pt", beam_size=1, vad_filter=True
                )
                return " ".join(s.text for s in segmentos).strip()
            except Exception:
                pass

        return ""
