"""
voz/tts.py - Síntese de voz (TTS) com Piper local (100% offline), fallback para espeak-ng
e para tons sintéticos, com reprodução imediata e suporte a interrupção.
"""
from __future__ import annotations

import math
import os
import random
import re
import shutil
import struct
import subprocess
import tempfile
import threading
import time
import wave
from pathlib import Path
from typing import Any, Dict, List, Optional

from core.config_loader import ConfigManager

PROJETO_DIR = Path(__file__).resolve().parent.parent
AUDIO_DIR = PROJETO_DIR / "assets" / "audio"
MODELOS_DIR = PROJETO_DIR / "modelos_voz"
MODELO_PADRAO = "pt_BR-faber-medium"
# Arquivos de áudio com até esta duração são os bipes do fallback, não fala de verdade.
DURACAO_MAXIMA_BIPE_S = 0.5


class MotorPiper:
    """Carrega o modelo Piper uma única vez e sintetiza fala em arquivo .wav."""

    def __init__(self, config_mgr: Optional[ConfigManager] = None):
        cfg = (config_mgr or ConfigManager()).obter_voz() or {}
        nome = str(cfg.get("piper_modelo", MODELO_PADRAO))
        caminho = Path(nome)
        if not caminho.suffix:
            caminho = MODELOS_DIR / f"{nome}.onnx"
        elif not caminho.is_absolute():
            caminho = PROJETO_DIR / caminho
        self.caminho_modelo = caminho
        self.ritmo = float(cfg.get("piper_ritmo", 1.0))  # >1.0 = mais lento
        self._voz: Any = None
        self._falhou = False
        self._lock = threading.Lock()

    def disponivel(self) -> bool:
        """True se o modelo existe no disco e o carregamento não falhou antes."""
        return not self._falhou and self.caminho_modelo.exists()

    def _carregar(self) -> Any:
        with self._lock:
            if self._voz is None and not self._falhou:
                try:
                    from piper import PiperVoice
                    self._voz = PiperVoice.load(str(self.caminho_modelo))
                except Exception as e:
                    print(f"[Jarvis] Piper indisponível ({e}). Usando espeak-ng.")
                    self._falhou = True
            return self._voz

    def sintetizar(self, texto: str, destino: Path) -> bool:
        """Gera `destino` (.wav) com a voz do Piper. Retorna False se algo falhar."""
        if not texto or not texto.strip() or not self.disponivel():
            return False
        voz = self._carregar()
        if voz is None:
            return False
        try:
            try:
                from piper import SynthesisConfig
                syn_config = SynthesisConfig(length_scale=self.ritmo)
            except Exception:
                syn_config = None
            with wave.open(str(destino), "wb") as wf:
                if syn_config is not None:
                    voz.synthesize_wav(texto, wf, syn_config=syn_config)
                else:
                    voz.synthesize_wav(texto, wf)
            return destino.exists() and destino.stat().st_size > 1000
        except Exception as e:
            print(f"[Jarvis] Falha ao sintetizar com Piper: {e}")
            return False


class TocadorAudio:
    """Gerencia reprodução de áudio rápida com suporte a interrupção."""

    def __init__(self):
        self._processo_atual: Optional[subprocess.Popen] = None
        self._cache_audio: Dict[Path, tuple[int, int, Any, int]] = {}
        self.ultimo_inicio_reproducao: Optional[float] = None

    def interromper(self) -> None:
        """Interrompe a fala ou áudio atual se estiver tocando."""
        # Para o sounddevice se estiver tocando
        try:
            import sounddevice as sd
            sd.stop()
        except Exception:
            pass
        if self._processo_atual and self._processo_atual.poll() is None:
            try:
                self._processo_atual.terminate()
                self._processo_atual.wait(timeout=0.3)
            except Exception:
                pass
            self._processo_atual = None

    def tocar_arquivo(self, caminho: Path, bloqueante: bool = False) -> None:
        """Toca um arquivo .wav via sounddevice (primário) ou paplay/aplay (fallback)."""
        self.ultimo_inicio_reproducao = None
        if not caminho.exists():
            return

        self.interromper()

        # Primário: sounddevice + soundfile (evita conflito de sink do PulseAudio)
        try:
            import soundfile as sf
            import sounddevice as sd

            caminho_cache = caminho.resolve()
            stat = caminho_cache.stat()
            assinatura = (stat.st_mtime_ns, stat.st_size)
            cacheado = self._cache_audio.get(caminho_cache)
            if cacheado and cacheado[:2] == assinatura:
                _, _, data, sr = cacheado
            else:
                data, sr = sf.read(str(caminho_cache), dtype="float32")
                if data.ndim == 1:
                    data = data.reshape(-1, 1)
                self._cache_audio[caminho_cache] = (*assinatura, data, sr)
            sd.play(data, sr)
            self.ultimo_inicio_reproducao = time.perf_counter()
            if bloqueante:
                sd.wait()
            return
        except Exception:
            pass

        # Fallback: paplay / aplay / ffplay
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
            self.ultimo_inicio_reproducao = time.perf_counter()
            if bloqueante:
                p.wait()
                self._processo_atual = None
        except Exception:
            pass


class GeradorAudioPredefinido:
    """Gera e gerencia áudios pré-gerados instantâneos em assets/audio/."""

    def __init__(self, audio_dir: Optional[Path] = None, motor: Optional[MotorPiper] = None):
        self.audio_dir = audio_dir or AUDIO_DIR
        self.audio_dir.mkdir(parents=True, exist_ok=True)
        self.motor = motor or MotorPiper()

    @staticmethod
    def _eh_bipe(caminho: Path) -> bool:
        """Detecta os tons de fallback (0,4 s) que foram gravados no lugar da fala."""
        try:
            with wave.open(str(caminho), "rb") as w:
                return (w.getnframes() / float(w.getframerate())) <= DURACAO_MAXIMA_BIPE_S
        except Exception:
            return True

    def _precisa_gerar(self, caminho: Path, forcar: bool) -> bool:
        if forcar or not caminho.exists():
            return True
        # Só troca um bipe antigo se houver um motor de voz de verdade disponível.
        tem_motor_real = self.motor.disponivel() or bool(shutil.which("espeak-ng"))
        return tem_motor_real and self._eh_bipe(caminho)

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
        """Tenta Piper, depois espeak-ng; fallback para um tom sintético."""
        if self.motor.sintetizar(texto, caminho):
            return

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

    def gerar_todos(self, forcar: bool = False) -> None:
        """Gera os conjuntos de áudios pré-definidos para respostas instantâneas (<300ms)."""
        variacoes_sim = [
            ("sim_senhor_1.wav", "Sim, senhor."),
            ("sim_senhor_2.wav", "Sim, senhor."),
            ("sim_senhor_3.wav", "Às ordens, senhor."),
        ]
        for nome, texto in variacoes_sim:
            p = self.audio_dir / nome
            if self._precisa_gerar(p, forcar):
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
            if self._precisa_gerar(p, forcar):
                self.sintetizar_ou_simular(texto, p)


class SintetizadorVoz:
    """Sintetizador TTS para falas dinâmicas do Jarvis."""

    def __init__(self, config_mgr: Optional[ConfigManager] = None):
        self.config_mgr = config_mgr or ConfigManager()
        self.tocador = TocadorAudio()
        self.motor = MotorPiper(self.config_mgr)
        self.gerador_pre = GeradorAudioPredefinido(motor=self.motor)
        self.gerador_pre.gerar_todos()

    def falar_sim_senhor_instantaneo(self, bloqueante: bool = False) -> None:
        """Inicia 'Sim, senhor' imediatamente; aguarda o fim se solicitado."""
        arquivos = list(AUDIO_DIR.glob("sim_senhor_*.wav"))
        if arquivos:
            escolhido = random.choice(arquivos)
            self.tocador.tocar_arquivo(escolhido, bloqueante=bloqueante)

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

    @staticmethod
    def limpar_para_fala(texto: str) -> str:
        """Tira markdown, emojis e marcadores que não devem ser lidos em voz alta."""
        t = re.sub(r"[*_`#>]+", "", texto)
        t = re.sub("[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F]", "", t)
        t = t.replace("•", " ")
        t = re.sub(r"\s*\n+\s*", ". ", t)
        t = re.sub(r"([.!?:])\s*\.", r"\1", t)
        return re.sub(r"\s+", " ", t).strip()

    def _falar_com_piper(self, texto: str, bloqueante: bool) -> bool:
        """Fala com a voz do Piper. Retorna False se o Piper não puder ser usado."""
        if not self.motor.disponivel():
            return False
        destino = Path(tempfile.gettempdir()) / "jarvis_fala.wav"
        self.tocador.interromper()
        if not self.motor.sintetizar(texto, destino):
            return False
        self.tocador.tocar_arquivo(destino, bloqueante=bloqueante)
        return True

    def falar_dinamico(self, texto: str, bloqueante: bool = True) -> None:
        """
        Sintetiza e fala o texto (Piper -> espeak-ng -> som pré-gravado).
        Limita a `fala_max_frases` frases (padrão 3) para respostas curtas.
        """
        if not texto or not texto.strip():
            return

        self.tocador.ultimo_inicio_reproducao = None

        texto_limpo = self.limpar_para_fala(texto)
        max_frases = int((self.config_mgr.obter_voz() or {}).get("fala_max_frases", 3))
        frases = re.split(r"(?<=[.!?])\s+", texto_limpo)
        texto_curto = " ".join(frases[:max_frases]).strip()
        if not texto_curto:
            return

        from core.eventos import barramento
        barramento.publicar("estado", "falando")
        # Amplitude estimada pelo comprimento do texto (proxy de volume sem processar áudio)
        amplitude = min(1.0, 0.4 + len(texto_curto) / 200.0)
        barramento.publicar("nivel_voz_jarvis", amplitude)

        try:
            if self._falar_com_piper(texto_curto, bloqueante):
                pass
            elif shutil.which("espeak-ng"):
                cmd = ["espeak-ng", "-v", "pt-br", "-s", "155", texto_curto]
                self.tocador.interromper()
                processo = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                self.tocador._processo_atual = processo
                self.tocador.ultimo_inicio_reproducao = time.perf_counter()
                if bloqueante:
                    processo.wait()
                    self.tocador._processo_atual = None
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
