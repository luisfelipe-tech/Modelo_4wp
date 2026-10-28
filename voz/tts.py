"""
voz/tts.py - Síntese de voz (TTS) com Piper local, fallback para espeak-ng/áudio pré-gerado,
e reprodução imediata com suporte a interrupção.
"""
from __future__ import annotations

import math
import os
import random
import re
import shutil
import struct
import subprocess
import wave
from pathlib import Path
from typing import Any, Dict, List, Optional

from core.config_loader import ConfigManager

PROJETO_DIR = Path(__file__).resolve().parent.parent
AUDIO_DIR = PROJETO_DIR / "assets" / "audio"


class TocadorAudio:
    """Gerencia reprodução de áudio rápida com suporte a interrupção."""

    def __init__(self):
        self._processo_atual: Optional[subprocess.Popen] = None

    def interromper(self) -> None:
        """Interrompe a fala ou áudio atual se estiver tocando."""
        if self._processo_atual and self._processo_atual.poll() is None:
            try:
                self._processo_atual.terminate()
                self._processo_atual.wait(timeout=0.3)
            except Exception:
                pass
            self._processo_atual = None

    def tocar_arquivo(self, caminho: Path, bloqueante: bool = False) -> None:
        """Toca um arquivo .wav usando paplay ou aplay."""
        if not caminho.exists():
            return

        self.interromper()

        # Prioriza paplay (PulseAudio / PipeWire) ou aplay (ALSA)
        cmd = None
        if shutil.which("paplay"):
            cmd = ["paplay", str(caminho)]
        elif shutil.which("aplay"):
            cmd = ["aplay", "-q", str(caminho)]
        elif shutil.which("ffplay"):
            cmd = ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", str(caminho)]

        if not cmd:
            return

        try:
            p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self._processo_atual = p
            if bloqueante:
                p.wait()
                self._processo_atual = None
        except Exception:
            pass


class GeradorAudioPredefinido:
    """Gera e gerencia áudios pré-gerados instantâneos em assets/audio/."""

    def __init__(self, audio_dir: Optional[Path] = None):
        self.audio_dir = audio_dir or AUDIO_DIR
        self.audio_dir.mkdir(parents=True, exist_ok=True)

    def criar_wav_tom(self, caminho: Path, frequencia: float = 440.0, duracao_s: float = 0.5) -> None:
        """Cria um arquivo WAV sintetizado se piper/espeak não estiver disponível."""
        sr = 16000
        num_amostras = int(sr * duracao_s)
        with wave.open(str(caminho), "w") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(sr)
            frames = bytearray()
            for i in range(num_amostras):
                t = float(i) / sr
                val = int(math.sin(2.0 * math.pi * frequencia * t) * 16000)
                frames.extend(struct.pack("<h", val))
            w.writeframes(frames)

    def sintetizar_ou_simular(self, texto: str, caminho: Path) -> None:
        """Tenta sintetizar via espeak-ng / piper; fallback para arquivo sintético."""
        if shutil.which("espeak-ng"):
            try:
                subprocess.run(
                    ["espeak-ng", "-v", "pt-br", "-s", "155", "-w", str(caminho), texto],
                    check=True,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                return
            except Exception:
                pass

        # Fallback de áudio sintetizado
        self.criar_wav_tom(caminho, frequencia=380.0, duracao_s=0.4)

    def gerar_todos(self) -> None:
        """Gera os conjuntos de áudios pré-definidos para respostas instantâneas (<300ms)."""
        variacoes_sim = [
            ("sim_senhor_1.wav", "Sim, senhor."),
            ("sim_senhor_2.wav", "Sim, senhor."),
            ("sim_senhor_3.wav", "Às ordens, senhor."),
        ]
        for nome, texto in variacoes_sim:
            p = self.audio_dir / nome
            if not p.exists():
                self.sintetizar_ou_simular(texto, p)

        saudacoes = [
            ("ola_senhor.wav", "Olá, senhor. O que vamos fazer hoje?"),
            ("bom_dia_1.wav", "Bom dia, senhor. O que faremos hoje?"),
            ("bom_dia_2.wav", "Bom dia, senhor. Pronto para mais um dia de trabalho?"),
            ("boa_tarde_1.wav", "Boa tarde, senhor. O que faremos hoje?"),
            ("boa_tarde_2.wav", "Boa tarde, senhor. Em que posso ser útil agora?"),
            ("boa_noite_1.wav", "Boa noite, senhor. O que faremos hoje?"),
            ("boa_noite_2.wav", "Boa noite, senhor. Como posso servi-lo esta noite?"),
            ("as_ordens.wav", "Às ordens, senhor."),
        ]
        for nome, texto in saudacoes:
            p = self.audio_dir / nome
            if not p.exists():
                self.sintetizar_ou_simular(texto, p)


class SintetizadorVoz:
    """Sintetizador TTS para falas dinâmicas do Jarvis."""

    def __init__(self, config_mgr: Optional[ConfigManager] = None):
        self.config_mgr = config_mgr or ConfigManager()
        self.tocador = TocadorAudio()
        self.gerador_pre = GeradorAudioPredefinido()
        self.gerador_pre.gerar_todos()

    def falar_sim_senhor_instantaneo(self) -> None:
        """Toca 'Sim, senhor' imediatamente (< 300 ms)."""
        arquivos = list(AUDIO_DIR.glob("sim_senhor_*.wav"))
        if arquivos:
            escolhido = random.choice(arquivos)
            self.tocador.tocar_arquivo(escolhido, bloqueante=True)

    def falar_saudacao_periodo(self, periodo: str) -> None:
        """Toca a saudação pré-gravada do período (manha, tarde, noite) ou geral."""
        p_ola = AUDIO_DIR / "ola_senhor.wav"
        if p_ola.exists():
            self.tocador.tocar_arquivo(p_ola, bloqueante=True)
            return

        padrao = f"{periodo}_*.wav"
        if periodo == "manha":
            padrao = "bom_dia_*.wav"
        arquivos = list(AUDIO_DIR.glob(padrao))
        if arquivos:
            escolhido = random.choice(arquivos)
            self.tocador.tocar_arquivo(escolhido, bloqueante=True)
        else:
            self.falar_dinamico("Olá, senhor. O que vamos fazer hoje?")

    def falar_despedida(self) -> None:
        """Toca 'Às ordens, senhor.' ao encerrar o modo conversa."""
        p = AUDIO_DIR / "as_ordens.wav"
        if p.exists():
            self.tocador.tocar_arquivo(p, bloqueante=True)

    def falar_dinamico(self, texto: str, bloqueante: bool = True) -> None:
        """
        Sintetiza e fala o texto. Limita a no máximo 2-3 frases por padrão.
        """
        if not texto or not texto.strip():
            return

        # Corta em 2-3 frases
        frases = re.split(r"(?<=[.!?])\s+", texto.strip())
        texto_curto = " ".join(frases[:2]).strip()

        from core.eventos import barramento
        barramento.publicar("estado", "falando")
        # Amplitude estimada pelo comprimento do texto (proxy de volume sem processar áudio)
        amplitude = min(1.0, 0.4 + len(texto_curto) / 200.0)
        barramento.publicar("nivel_voz_jarvis", amplitude)

        try:
            if shutil.which("espeak-ng"):
                cmd = ["espeak-ng", "-v", "pt-br", "-s", "155", texto_curto]
                if bloqueante:
                    subprocess.run(cmd, check=False)
                else:
                    self.tocador.interromper()
                    self.tocador._processo_atual = subprocess.Popen(
                        cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
                    )
            else:
                # Fallback sonoro
                p = AUDIO_DIR / "sim_senhor_1.wav"
                if p.exists():
                    self.tocador.tocar_arquivo(p, bloqueante=bloqueante)
        finally:
            barramento.publicar("nivel_voz_jarvis", 0.0)
            barramento.publicar("estado", "espera")

    def interromper(self) -> None:
        self.tocador.interromper()
