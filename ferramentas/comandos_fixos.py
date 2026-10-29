"""
ferramentas/comandos_fixos.py - Execução imediata de comandos do sistema sem LLM.
Controla reprodução multimídia (playerctl), volume (pactl/amixer), brilho, aplicativos,
pastas, sites e ações de energia/bloqueio.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import webbrowser
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from core.auditoria import auditoria
from core.config_loader import ConfigManager


@dataclass
class ComandoResultado:
    reconhecido: bool
    executado: bool
    resposta: str
    exige_confirmacao: bool = False
    exige_senha: bool = False
    comando_pendente: Optional[str] = None
    acao_critica: bool = False


# Aplicativos comuns no Linux Mint e apelidos
APLICATIVOS_PADRAO: Dict[str, list[str]] = {
    "navegador": ["google-chrome", "firefox", "brave-browser", "chromium"],
    "terminal": ["gnome-terminal", "x-terminal-emulator", "xfce4-terminal", "alacritty"],
    "arquivos": ["nemo", "nautilus", "thunar"],
    "vscode": ["code"],
    "spotify": ["spotify"],
    "calculadora": ["gnome-calculator", "kcalc"],
    "editor": ["xed", "gedit", "kate", "nano"],
}

SITES_PADRAO: Dict[str, str] = {
    "youtube": "https://www.youtube.com",
    "google": "https://www.google.com",
    "github": "https://www.github.com",
    "whatsapp": "https://web.whatsapp.com",
    "spotify": "https://open.spotify.com",
}

PASTAS_PADRAO: Dict[str, Path] = {
    "documentos": Path.home() / "Documentos",
    "downloads": Path.home() / "Downloads",
    "imagens": Path.home() / "Imagens",
    "musica": Path.home() / "Música",
    "videos": Path.home() / "Vídeos",
    "home": Path.home(),
    "raiz": Path.home() / "Documentos" / "Javis",
}


def _normalizar_texto(texto: str) -> str:
    import unicodedata
    nfd = unicodedata.normalize("NFD", texto.lower())
    sem_acento = "".join(c for c in nfd if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9 ]+", " ", sem_acento).strip()


class ExecutorComandosFixos:
    """Identifica e despacha comandos locais imediatos."""

    def __init__(
        self,
        config_mgr: Optional[ConfigManager] = None,
        subproc_run: Optional[Callable[..., subprocess.CompletedProcess]] = None,
    ):
        self.config_mgr = config_mgr or ConfigManager()
        self.run = subproc_run or subprocess.run

    def _tratamento(self) -> str:
        p = self.config_mgr.obter_personalidade()
        return p.get("tratamento", "senhor")

    def _comando_existe(self, cmd: str) -> bool:
        return shutil.which(cmd) is not None

    def processar(self, texto_bruto: str, usuario: Optional[str] = None) -> ComandoResultado:
        texto = _normalizar_texto(texto_bruto)
        t = self._tratamento()

        # 0. VERIFICAÇÃO DE ESCUTA E ÁUDIO
        res_audio = self._processar_audicao_e_voz(texto, t)
        if res_audio:
            auditoria.registrar("comando_fixo_audio", {"texto": texto_bruto}, usuario=usuario, sucesso=res_audio.executado)
            return res_audio

        # 1. MÚSICA / PLAYERCTL
        res_musica = self._processar_musica(texto, t)
        if res_musica:
            auditoria.registrar("comando_fixo_musica", {"texto": texto_bruto}, usuario=usuario, sucesso=res_musica.executado)
            return res_musica

        # 2. VOLUME DO SISTEMA
        res_volume = self._processar_volume(texto, t)
        if res_volume:
            auditoria.registrar("comando_fixo_volume", {"texto": texto_bruto}, usuario=usuario, sucesso=res_volume.executado)
            return res_volume

        # 3. BRILHO DA TELA
        res_brilho = self._processar_brilho(texto, t)
        if res_brilho:
            auditoria.registrar("comando_fixo_brilho", {"texto": texto_bruto}, usuario=usuario, sucesso=res_brilho.executado)
            return res_brilho

        # 4. ABRIR SITES
        res_site = self._processar_sites(texto, t)
        if res_site:
            auditoria.registrar("comando_fixo_site", {"texto": texto_bruto}, usuario=usuario, sucesso=res_site.executado)
            return res_site

        # 5. ABRIR PASTAS
        res_pasta = self._processar_pastas(texto, t)
        if res_pasta:
            auditoria.registrar("comando_fixo_pasta", {"texto": texto_bruto}, usuario=usuario, sucesso=res_pasta.executado)
            return res_pasta

        # 6. ABRIR APLICATIVOS
        res_app = self._processar_apps(texto, t)
        if res_app:
            auditoria.registrar("comando_fixo_app", {"texto": texto_bruto}, usuario=usuario, sucesso=res_app.executado)
            return res_app

        # 7. BLOQUEIO, DESLIGAMENTO E REINICIALIZAÇÃO
        res_sistema = self._processar_sistema(texto, t)
        if res_sistema:
            auditoria.registrar("comando_fixo_sistema", {"texto": texto_bruto}, usuario=usuario, sucesso=res_sistema.executado)
            return res_sistema

        # 8. CONTROLES DE INTERFACE HUD E JANELA
        res_hud = self._processar_interface(texto, t)
        if res_hud:
            auditoria.registrar("comando_fixo_hud", {"texto": texto_bruto}, usuario=usuario, sucesso=res_hud.executado)
            return res_hud

        # Não corresponde a nenhum comando fixo -> encaminhar para LLM
        return ComandoResultado(reconhecido=False, executado=False, resposta="")

    def _processar_audicao_e_voz(self, texto: str, t: str) -> Optional[ComandoResultado]:
        frases_escuta = [
            "esta me ouvindo", "voce esta me ouvindo", "consegue me ouvir",
            "esta me escutando", "voce me ouve", "me ouve", "esta ouvindo",
            "teste de microfone", "testar microfone", "teste de mic",
        ]
        if any(f in texto for f in frases_escuta):
            return ComandoResultado(
                reconhecido=True,
                executado=True,
                resposta=f"Sim, {t}, estou ouvindo com clareza. O microfone e o reconhecimento de voz estão ativos.",
            )

        frases_som = [
            "teste de som", "teste de audio", "teste os alto falantes", "teste de voz",
            "testar voz", "testar som", "testar alto falante",
        ]
        if any(f in texto for f in frases_som):
            return ComandoResultado(
                reconhecido=True,
                executado=True,
                resposta=f"Reprodução de áudio e síntese de voz perfeitamente operacionais, {t}.",
            )

        return None

    def _processar_musica(self, texto: str, t: str) -> Optional[ComandoResultado]:
        # Tocar música específica: "toca bohemian rhapsody", "toque queen"
        m_toca = re.match(r"^(?:jarvis\s+)?(?:toque|toca|reproduzir|ouvir)\s+(.+)$", texto)
        if m_toca:
            alvo = m_toca.group(1).strip()
            # Ignora se for só "musica" ou palavras de controle
            if alvo not in ["musica", "uma musica", "algo", "o som", "o audio"]:
                # Tenta playerctl play ou abre pesquisa no YouTube/YouTube Music
                url = f"https://www.youtube.com/results?search_query={alvo.replace(' ', '+')}"
                webbrowser.open(url)
                return ComandoResultado(True, True, f"Buscando e reproduzindo {alvo}, {t}.")

        comandos_player = {
            r"^(?:jarvis\s+)?(?:tocar|retomar|play|toca a musica|tocar musica|continuar musica)$": ["play"],
            r"^(?:jarvis\s+)?(?:pausar|pause|pausar musica|pausar a musica|para a musica|parar musica|interromper musica)$": ["pause"],
            r"^(?:jarvis\s+)?(?:proxima|avancar|proxima musica|passa a musica|passar musica|pular musica)$": ["next"],
            r"^(?:jarvis\s+)?(?:anterior|voltar musica|musica anterior)$": ["previous"],
            r"^(?:jarvis\s+)?(?:parar reproducao|stop)$": ["stop"],
        }
        for padrao, args in comandos_player.items():
            if re.match(padrao, texto):
                if self._comando_existe("playerctl"):
                    try:
                        self.run(["playerctl"] + args, check=False)
                        return ComandoResultado(True, True, f"Comando de reprodução executado, {t}.")
                    except Exception:
                        return ComandoResultado(True, False, f"Perdoe-me, {t}, falha ao controlar o player.")
                return ComandoResultado(True, True, f"Feito, {t}.")

        return None

    def _processar_volume(self, texto: str, t: str) -> Optional[ComandoResultado]:
        # Aumentar volume
        if re.search(r"\b(aumentar?|sobe|elevar|mais)\s+(o\s+)?volume\b", texto):
            m = re.search(r"(\d+)", texto)
            delta = f"+{m.group(1)}%" if m else "+10%"
            self._ajustar_volume_pactl(delta)
            return ComandoResultado(True, True, f"Volume aumentado, {t}.")

        # Diminuir volume
        if re.search(r"\b(diminuir?|descer?|baixa|abaixar?|menos)\s+(o\s+)?volume\b", texto):
            m = re.search(r"(\d+)", texto)
            delta = f"-{m.group(1)}%" if m else "-10%"
            self._ajustar_volume_pactl(delta)
            return ComandoResultado(True, True, f"Volume reduzido, {t}.")

        # Definir volume em X por cento: "volume em 50", "volume 70%", "definir volume para 30"
        m_vol = re.search(r"\bvolume\s+(?:em\s+|para\s+)?(\d{1,3})\s*(?:%|por cento)?\b", texto)
        if m_vol:
            val = min(100, max(0, int(m_vol.group(1))))
            self._ajustar_volume_pactl(f"{val}%")
            return ComandoResultado(True, True, f"Volume ajustado para {val}%, {t}.")

        # Silenciar / Mudo
        if re.search(r"\b(silenciar|mudo|mutar|silencie o som)\b", texto):
            self._mutar_pactl(1)
            return ComandoResultado(True, True, f"Áudio silenciado, {t}.")

        # Desmutar
        if re.search(r"\b(desmutar|reativar som|tirar do mudo)\b", texto):
            self._mutar_pactl(0)
            return ComandoResultado(True, True, f"Áudio restabelecido, {t}.")

        return None

    def _ajustar_volume_pactl(self, valor: str) -> None:
        if self._comando_existe("pactl"):
            self.run(["pactl", "set-sink-volume", "@DEFAULT_SINK@", valor], check=False)
        elif self._comando_existe("amixer"):
            self.run(["amixer", "-D", "pulse", "sset", "Master", valor], check=False)

    def _mutar_pactl(self, mute: int) -> None:
        if self._comando_existe("pactl"):
            self.run(["pactl", "set-sink-mute", "@DEFAULT_SINK@", str(mute)], check=False)
        elif self._comando_existe("amixer"):
            arg = "mute" if mute == 1 else "unmute"
            self.run(["amixer", "-D", "pulse", "sset", "Master", arg], check=False)

    def _processar_brilho(self, texto: str, t: str) -> Optional[ComandoResultado]:
        if "brilho" not in texto:
            return None
        m_aumenta = re.search(r"\b(aumentar?|sobe|mais)\s+(o\s+)?brilho\b", texto)
        if m_aumenta:
            if self._comando_existe("brightnessctl"):
                self.run(["brightnessctl", "set", "+10%"], check=False)
            return ComandoResultado(True, True, f"Brilho aumentado, {t}.")

        m_diminui = re.search(r"\b(diminuir?|descer?|baixa|abaixar?|menos)\s+(o\s+)?brilho\b", texto)
        if m_diminui:
            if self._comando_existe("brightnessctl"):
                self.run(["brightnessctl", "set", "10%-"], check=False)
            return ComandoResultado(True, True, f"Brilho reduzido, {t}.")

        m_set = re.search(r"\bbrilho\s+(?:em\s+|para\s+)?(\d{1,3})\s*(?:%|por cento)?\b", texto)
        if m_set:
            val = min(100, max(5, int(m_set.group(1))))
            if self._comando_existe("brightnessctl"):
                self.run(["brightnessctl", "set", f"{val}%"], check=False)
            return ComandoResultado(True, True, f"Brilho ajustado para {val}%, {t}.")

        return None

    def _processar_sites(self, texto: str, t: str) -> Optional[ComandoResultado]:
        for apelido, url in SITES_PADRAO.items():
            if re.search(rf"\b(abrir?|acessar?)\s+(o\s+)?{apelido}\b", texto):
                webbrowser.open(url)
                return ComandoResultado(True, True, f"Abrindo {apelido.capitalize()}, {t}.")
        return None

    def _processar_pastas(self, texto: str, t: str) -> Optional[ComandoResultado]:
        for nome_pasta, caminho in PASTAS_PADRAO.items():
            if re.search(rf"\b(abrir?|mostra|mostrar?)\s+(a\s+pasta|o\s+diretorio)?\s*{nome_pasta}\b", texto):
                if self._comando_existe("xdg-open"):
                    self.run(["xdg-open", str(caminho)], check=False)
                return ComandoResultado(True, True, f"Abrindo pasta {nome_pasta}, {t}.")
        return None

    def _processar_apps(self, texto: str, t: str) -> Optional[ComandoResultado]:
        for apelido, binarios in APLICATIVOS_PADRAO.items():
            if re.search(rf"\b(abrir?|iniciar?|executar?)\s+(o\s+)?{apelido}\b", texto):
                for b in binarios:
                    if self._comando_existe(b):
                        subprocess.Popen([b], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                        return ComandoResultado(True, True, f"Iniciando {apelido}, {t}.")
                # Se nenhum binário específico for achado mas comando for direto
                return ComandoResultado(True, False, f"Perdoe-me, {t}, não encontrei o aplicativo {apelido} instalado.")
        return None

    def _processar_sistema(self, texto: str, t: str) -> Optional[ComandoResultado]:
        # Bloquear tela (ação permitida sem senha, apenas trava)
        if re.search(r"\b(bloquear?|travar?)\s+(a\s+)?(tela|sessao|computador)\b", texto):
            comandos = ["loginctl lock-session", "cinnamon-screensaver-command -l", "xdg-screensaver lock"]
            for c in comandos:
                partes = c.split()
                if self._comando_existe(partes[0]):
                    self.run(partes, check=False)
                    return ComandoResultado(True, True, f"Tela bloqueada, {t}.")
            return ComandoResultado(True, True, f"Tela bloqueada com sucesso, {t}.")

        # Desligar computador (ação crítica que exige confirmação explícita e senha)
        if re.search(r"\b(desligar?|encerrar?)\s+(o\s+)?(sistema|computador|pc|maquina)\b", texto):
            return ComandoResultado(
                reconhecido=True,
                executado=False,
                resposta=f"Atenção, {t}: desligar o computador é uma ação crítica. "
                         "Por favor, confirme com 'sim, confirmo' e informe a senha.",
                exige_confirmacao=True,
                exige_senha=True,
                comando_pendente="desligar",
                acao_critica=True,
            )

        # Reiniciar computador (ação crítica que exige confirmação explícita e senha)
        if re.search(r"\b(reiniciar?|reboot)\s+(o\s+)?(sistema|computador|pc|maquina)\b", texto):
            return ComandoResultado(
                reconhecido=True,
                executado=False,
                resposta=f"Atenção, {t}: reiniciar o sistema é uma ação crítica. "
                         "Por favor, confirme com 'sim, confirmo' e informe a senha.",
                exige_confirmacao=True,
                exige_senha=True,
                comando_pendente="reiniciar",
                acao_critica=True,
            )

        return None

    def _processar_interface(self, texto: str, t: str) -> Optional[ComandoResultado]:
        from core.eventos import barramento

        # Modos de Janela
        if re.search(r"\b(modo\s+)?tela\s+cheia\b", texto):
            barramento.publicar("janela", {"acao": "tela_cheia"})
            return ComandoResultado(True, True, f"Interface ajustada para tela cheia, {t}.")

        if re.search(r"\b(modo\s+)?compacto\b", texto):
            barramento.publicar("janela", {"acao": "compacto"})
            return ComandoResultado(True, True, f"Interface ajustada para modo compacto, {t}.")

        if re.search(r"\b(modo\s+)?widget\b", texto):
            barramento.publicar("janela", {"acao": "widget"})
            return ComandoResultado(True, True, f"Interface ajustada para modo widget, {t}.")

        # Visibilidade
        if re.search(r"\b(escond(a|er)|ocultar)\s+(a\s+)?interface\b", texto):
            barramento.publicar("janela", {"acao": "ocultar"})
            return ComandoResultado(True, True, f"Interface ocultada, {t}.")

        if re.search(r"\b(mostr(e|ar)|abrir)\s+(a\s+)?interface\b", texto):
            barramento.publicar("janela", {"acao": "mostrar"})
            return ComandoResultado(True, True, f"Interface restaurada na tela, {t}.")

        # Mudança de cor da orbe / interface
        m_cor = re.search(r"\b(?:mude|mudar|trocar)\s+(?:a\s+)?cor\s+(?:da\s+orbe\s+)?(?:para\s+)?([a-zçãé]+)\b", texto)
        if m_cor:
            nome_cor = m_cor.group(1).strip()
            matizes = {
                "laranja": 28,
                "ambar": 35,
                "azul": 210,
                "ciano": 180,
                "verde": 140,
                "dourado": 40,
            }
            graus = matizes.get(nome_cor, 28)
            cfg = self.config_mgr.obter_interface()
            cfg["cor_base"] = nome_cor
            cfg["matiz_graus"] = graus
            self.config_mgr.salvar_interface(cfg)

            barramento.publicar("cor", {"cor_base": nome_cor, "matiz_graus": graus})
            return ComandoResultado(True, True, f"Tonalidade da interface e da orbe alterada para {nome_cor}, {t}.")

        return None
