"""
interface/janela.py - Gerenciador de janela nativa para o HUD do J.A.R.V.I.S.
Suporta pywebview (GTK/WebKit) com fallback automático para navegadores em modo aplicativo
(google-chrome --app, chromium --app, etc.), modos de exibição (tela cheia, compacto, widget)
e comandos de voz para controle da interface.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any, Dict, Optional

from core.auditoria import auditoria
from core.config_loader import ConfigManager
from core.eventos import barramento


_CAMINHOS_GI = (
    Path("/usr/lib/python3/dist-packages"),
    Path(f"/usr/lib/python{sys.version_info.major}.{sys.version_info.minor}/dist-packages"),
)


def _incluir_bindings_gtk_do_sistema() -> bool:
    """Torna os bindings GI da distribuição visíveis ao venv, se instalados."""
    for raiz in _CAMINHOS_GI:
        caminho = raiz / "gi"
        if caminho.is_dir():
            valor = str(raiz)
            if valor not in sys.path:
                sys.path.append(valor)
            return True
    return False


class GerenciadorJanela:
    """Controla a janela da interface gráfica do Jarvis."""

    def __init__(self, url: str = "http://127.0.0.1:8765", config_mgr: Optional[ConfigManager] = None):
        self.url = url
        self.config_mgr = config_mgr or ConfigManager()
        self.modo_atual: str = "compacto"
        self.visivel: bool = True
        self._janela_webview = None
        self._processo_navegador: Optional[subprocess.Popen] = None
        self._lock = threading.RLock()
        self._em_atualizacao = False

        # Inscreve no barramento para reagir a comandos de janela
        barramento.inscrever(self._on_evento_barramento)

    def _on_evento_barramento(self, tipo: str, dados: Any) -> None:
        if self._em_atualizacao:
            return

        if tipo == "janela" and isinstance(dados, dict):
            acao = dados.get("acao")
            if acao in ["tela_cheia", "modo_tela_cheia"] and self.modo_atual != "tela_cheia":
                self.definir_modo("tela_cheia", publicar_evento=False)
            elif acao in ["compacto", "modo_compacto"] and self.modo_atual != "compacto":
                self.definir_modo("compacto", publicar_evento=False)
            elif acao in ["widget", "modo_widget"] and self.modo_atual != "widget":
                self.definir_modo("widget", publicar_evento=False)
            elif acao in ["ocultar", "esconder"] and self.visivel:
                self.ocultar(publicar_evento=False)
            elif acao in ["mostrar", "abrir"] and not self.visivel:
                self.mostrar(publicar_evento=False)

    def abrir(self) -> bool:
        """Abre a janela nativa; retorna False quando usa navegador de fallback.

        O chamador executa este método na thread principal porque GTK exige
        que o loop de eventos do pywebview rode nessa thread.
        """
        cfg = self.config_mgr.obter_interface()
        self.modo_atual = cfg.get("modo_janela", "compacto")

        # Tentar pywebview
        try:
            _incluir_bindings_gtk_do_sistema()
            import webview

            largura, altura, on_top, fullscreen = self._obter_dimensoes_modo(self.modo_atual)
            self._janela_webview = webview.create_window(
                title="J.A.R.V.I.S. HUD",
                url=self.url,
                width=largura,
                height=altura,
                resizable=True,
                fullscreen=fullscreen,
                on_top=on_top,
                background_color="#06070a",
            )
            webview.start(gui="gtk")
            return True
        except Exception:
            # Fallback seguro para navegador em modo app
            self._abrir_navegador_modo_app()
            return False

    def _obter_dimensoes_modo(self, modo: str) -> tuple[int, int, bool, bool]:
        if modo == "widget":
            return (400, 480, True, False)  # Sempre no topo
        elif modo == "tela_cheia":
            return (1920, 1080, False, True)  # Fullscreen
        return (1080, 720, False, False)  # Compacto

    def _abrir_navegador_modo_app(self) -> None:
        """Abre navegador Chromium/Chrome/Brave em modo aplicativo isolado (--app=URL)."""
        navegadores = [
            ("google-chrome", f"--app={self.url}"),
            ("chromium", f"--app={self.url}"),
            ("chromium-browser", f"--app={self.url}"),
            ("brave-browser", f"--app={self.url}"),
            ("firefox", f"--new-window {self.url}"),
        ]

        for binario, args in navegadores:
            if shutil.which(binario):
                cmd = [binario] + args.split()
                try:
                    self._processo_navegador = subprocess.Popen(
                        cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
                    )
                    return
                except Exception:
                    continue

        # Fallback final com xdg-open / webbrowser
        import webbrowser
        webbrowser.open(self.url)

    def definir_modo(self, modo: str, publicar_evento: bool = True) -> str:
        """Altera entre 'tela_cheia', 'compacto' e 'widget'."""
        if modo not in {"tela_cheia", "compacto", "widget"}:
            raise ValueError("Modo de janela inválido.")
        with self._lock:
            self._em_atualizacao = True
            try:
                modo_anterior = self.modo_atual
                self.modo_atual = modo
                cfg = self.config_mgr.obter_interface()
                cfg["modo_janela"] = modo
                self.config_mgr.salvar_interface(cfg)

                if self._janela_webview:
                    try:
                        if modo == "tela_cheia":
                            if modo_anterior != "tela_cheia":
                                self._janela_webview.toggle_fullscreen()
                        else:
                            if modo_anterior == "tela_cheia":
                                self._janela_webview.toggle_fullscreen()
                            if modo == "widget":
                                self._janela_webview.resize(400, 480)
                                self._janela_webview.on_top = True
                            else:
                                self._janela_webview.resize(1080, 720)
                                self._janela_webview.on_top = False
                    except Exception:
                        pass

                if publicar_evento:
                    barramento.publicar("janela", {"acao": modo})
            finally:
                self._em_atualizacao = False

            t = self.config_mgr.obter_personalidade().get("tratamento", "senhor")
            return f"Interface configurada para o modo {modo.replace('_', ' ')}, {t}."

    def ocultar(self, publicar_evento: bool = True) -> str:
        with self._lock:
            self._em_atualizacao = True
            try:
                self.visivel = False
                if self._janela_webview:
                    try:
                        self._janela_webview.hide()
                    except Exception:
                        pass
                if publicar_evento:
                    barramento.publicar("janela", {"acao": "ocultar"})
            finally:
                self._em_atualizacao = False
            t = self.config_mgr.obter_personalidade().get("tratamento", "senhor")
            return f"Interface ocultada, {t}."

    def mostrar(self, publicar_evento: bool = True) -> str:
        with self._lock:
            self._em_atualizacao = True
            try:
                self.visivel = True
                if self._janela_webview:
                    try:
                        self._janela_webview.show()
                    except Exception:
                        pass
                if publicar_evento:
                    barramento.publicar("janela", {"acao": "mostrar"})
            finally:
                self._em_atualizacao = False
            t = self.config_mgr.obter_personalidade().get("tratamento", "senhor")
            return f"Interface restaurada, {t}."
