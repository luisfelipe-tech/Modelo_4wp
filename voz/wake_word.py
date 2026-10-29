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
        Verifica se o texto contém 'Jarvis' no início ou no meio, incluindo frases de ativação
        como 'está me ouvindo Jarvis', 'me ouve Jarvis', 'Jarvis você está aí', etc.
        Retorna (detectado: bool, comando_restante: str).
        """
        if not texto:
            return False, ""

        texto_limpo = texto.strip()

        # 1. Padrões de ativação conversacional direta ("está me ouvindo jarvis", "me ouve jarvis", etc.)
        padroes_conversacionais = [
            r"^(?:voc[eê]\s+)?est[aá]\s+me\s+ouvindo\s*[,.]?\s*jarvis\b[,.]?\s*(.*)$",
            r"^me\s+ouve\s*[,.]?\s*jarvis\b[,.]?\s*(.*)$",
            r"^jarvis\s*[,.]?\s*(?:voc[eê]\s+)?est[aá]\s+me\s+ouvindo\b[,.]?\s*(.*)$",
            r"^jarvis\s*[,.]?\s*(?:voc[eê]\s+)?est[aá]\s+a[ií]\b[,.]?\s*(.*)$",
            r"^(?:oi|ol[aá]|ei)\s+jarvis\b[,.]?\s*(.*)$",
        ]
        for padrao in padroes_conversacionais:
            m = re.match(padrao, texto_limpo, re.IGNORECASE)
            if m:
                comando = m.group(1).strip() if m.lastindex else ""
                return True, comando

        # 2. Padrão inicial simples
        padrao = r"^(?:ei\s+|ol[aá]\s+)?jarvis[,.]?\s*(.*)$"
        m = re.match(padrao, texto_limpo, re.IGNORECASE)
        if m:
            comando = m.group(1).strip()
            return True, comando

        # 3. Também detecta se jarvis está na frase
        if re.search(r"\bjarvis\b", texto_limpo, re.IGNORECASE):
            # Remove a palavra 'jarvis' e entrega o resto
            resto = re.sub(r"\bjarvis\b[,.]?", "", texto_limpo, flags=re.IGNORECASE).strip()
            resto = re.sub(r"^est[aá]\s+me\s+ouvindo\s*", "", resto, flags=re.IGNORECASE).strip()
            return True, resto

        return False, ""

    def detectar_no_audio(self, audio: np.ndarray) -> tuple[bool, str]:
        """Processa um chunk de áudio da memória. Retorna (detectado, comando_imediato)."""
        if self.pausado or len(audio) == 0:
            return False, ""

        # Nível de energia mínimo para evitar processar silêncio
        rms = np.sqrt(np.mean(audio**2))
        if rms < 0.0035:
            return False, ""

        if self.transcritor_rapido:
            texto = self.transcritor_rapido(audio)
            return self.detectar_no_texto(texto)

        return False, ""
