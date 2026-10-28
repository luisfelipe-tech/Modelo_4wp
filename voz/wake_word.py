"""
voz/wake_word.py - Detector de palavra de ativação ("Jarvis") local e leve.
Processa áudio exclusivamente em memória RAM sem gravar nada em disco.
"""
from __future__ import annotations

import re
import time
from typing import Callable, Optional

import numpy as np

from core.config_loader import ConfigManager


class DetectorWakeWord:
    """Detecta 'Jarvis' em buffers de áudio na memória."""

    def __init__(
        self,
        config_mgr: Optional[ConfigManager] = None,
        transcritor_rapido: Optional[Callable[[np.ndarray], str]] = None,
    ):
        self.config_mgr = config_mgr or ConfigManager()
        self.transcritor_rapido = transcritor_rapido
        self.pausado = False  # Pausa durante reprodução do TTS para evitar autoativação

    def pausar(self) -> None:
        self.pausado = True

    def retomar(self) -> None:
        self.pausado = False

    def detectar_no_texto(self, texto: str) -> tuple[bool, str]:
        """
        Verifica se o texto contém 'Jarvis' no início ou no meio.
        Retorna (detectado: bool, comando_restante: str).
        """
        if not texto:
            return False, ""

        texto_limpo = texto.strip()
        padrao = r"^(?:ei\s+|ola\s+)?jarvis[,.]?\s*(.*)$"
        m = re.match(padrao, texto_limpo, re.IGNORECASE)
        if m:
            comando = m.group(1).strip()
            return True, comando

        # Também detecta se jarvis está na frase
        if re.search(r"\bjarvis\b", texto_limpo, re.IGNORECASE):
            # Remove a palavra 'jarvis' e entrega o resto
            resto = re.sub(r"\bjarvis\b[,.]?", "", texto_limpo, flags=re.IGNORECASE).strip()
            return True, resto

        return False, ""

    def detectar_no_audio(self, audio: np.ndarray) -> tuple[bool, str]:
        """Processa um chunk de áudio da memória. Retorna (detectado, comando_imediato)."""
        if self.pausado or len(audio) == 0:
            return False, ""

        # Nível de energia mínimo para evitar processar silêncio
        rms = np.sqrt(np.mean(audio**2))
        if rms < 0.01:
            return False, ""

        if self.transcritor_rapido:
            texto = self.transcritor_rapido(audio)
            return self.detectar_no_texto(texto)

        return False, ""
