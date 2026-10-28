"""
interface/servidor.py - Servidor local seguro FastAPI + WebSocket para a interface HUD.
Escuta estritamente em 127.0.0.1 com autenticação por token de sessão efêmero.
"""
from __future__ import annotations

import asyncio
import json
import secrets
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set

from fastapi import FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

from core.auditoria import auditoria
from core.eventos import barramento

WEB_DIR = Path(__file__).resolve().parent / "web"


class ServidorHUD:
    """Gerencia a aplicação FastAPI e conexões WebSocket da interface HUD."""

    def __init__(
        self,
        token_sessao: Optional[str] = None,
        cerebro: Optional[Any] = None,
        despachante_mensagem: Optional[Callable[[str], str]] = None,
    ):
        self.token_sessao = token_sessao or secrets.token_urlsafe(24)
        self.cerebro = cerebro
        self.despachante_mensagem = despachante_mensagem
        self.conexoes_ativas: Set[WebSocket] = set()
        self._desinscrever_bus: Optional[Callable[[], None]] = None
        self._loop_eventos: Optional[asyncio.AbstractEventLoop] = None
        self._pausar_metricas: bool = False  # Pausa coleta quando janela está oculta

        self.app = FastAPI(title="J.A.R.V.I.S. HUD Interface", docs_url=None, redoc_url=None)
        self._configurar_rotas()

    def _configurar_rotas(self):
        # 1. Verificação de segurança de host local
        @self.app.middleware("http")
        async def verificar_host_local(request: Request, call_next):
            client_ip = request.client.host if request.client else ""
            if client_ip not in ["127.0.0.1", "localhost", "::1", "testclient"]:
                return HTMLResponse(content="Acesso restrito ao computador local.", status_code=403)
            return await call_next(request)

        # 2. Servir a página principal injetando o token de sessão
        @self.app.get("/", response_class=HTMLResponse)
        async def index(token: Optional[str] = None):
            # Se o token for passado e for incorreto, recusa
            if token is not None and token != self.token_sessao:
                raise HTTPException(status_code=403, detail="Token de sessão inválido.")

            index_path = WEB_DIR / "index.html"
            if not index_path.exists():
                return HTMLResponse("<h1>J.A.R.V.I.S. HUD em inicialização...</h1>")

            conteudo = index_path.read_text(encoding="utf-8")
            # Injeta token de sessão no HTML para o WebSocket usar sem expor na URL
            conteudo = conteudo.replace("__TOKEN_SESSAO__", self.token_sessao)
            return HTMLResponse(content=conteudo)

        # 3. Endpoint WebSocket seguro
        @self.app.websocket("/ws")
        async def websocket_endpoint(websocket: WebSocket, token: Optional[str] = Query(None)):
            # Validar cliente local e token de sessão
            client_host = websocket.client.host if websocket.client else ""
            if client_host not in ["127.0.0.1", "localhost", "::1", "testclient"]:
                await websocket.close(code=4003)
                return

            if token != self.token_sessao:
                await websocket.close(code=4003)
                return

            await websocket.accept()
            self.conexoes_ativas.add(websocket)

            # Envia snapshot de estado inicial
            snapshot = barramento.obter_snapshot()
            await websocket.send_text(json.dumps({"tipo": "snapshot", "dados": snapshot}))

            try:
                while True:
                    texto = await websocket.receive_text()
                    try:
                        msg = json.loads(texto)
                        await self._tratar_mensagem_cliente(msg, websocket)
                    except json.JSONDecodeError:
                        pass
            except WebSocketDisconnect:
                self.conexoes_ativas.discard(websocket)
            except Exception:
                self.conexoes_ativas.discard(websocket)

        # Servir arquivos estáticos (CSS, JS)
        if WEB_DIR.exists():
            self.app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")

    async def _tratar_mensagem_cliente(self, msg: Dict[str, Any], websocket: WebSocket) -> None:
        """Processa requisições que chegam da interface pelo WebSocket."""
        tipo = msg.get("tipo")
        dados = msg.get("dados")

        if tipo == "texto":
            # Entrada de texto do chat do HUD -> envia para o pipeline do cérebro
            texto_usuario = str(dados or "").strip()
            if not texto_usuario:
                return

            # Publica evento de mensagem do usuário
            barramento.publicar("mensagem", {"origem": "usuario", "texto": texto_usuario, "canal": "hud"})

            # Executa no cérebro
            resposta = ""
            if self.cerebro:
                resposta = self.cerebro.processar_texto(texto_usuario, canal="hud_chat")
            elif self.despachante_mensagem:
                resposta = self.despachante_mensagem(texto_usuario)
            else:
                resposta = "Comando recebido pela interface HUD, senhor."

            barramento.publicar("mensagem", {"origem": "jarvis", "texto": resposta, "canal": "hud"})

        elif tipo == "opcao_clicada":
            # Usuário clicou em uma opção no painel do modo consultivo
            escolha = str(dados or "").strip()
            barramento.publicar("mensagem", {"origem": "usuario", "texto": f"Opção selecionada: {escolha}", "canal": "hud"})
            if self.cerebro:
                resp = self.cerebro.processar_texto(escolha, canal="hud_click")
                barramento.publicar("mensagem", {"origem": "jarvis", "texto": resp, "canal": "hud"})

        elif tipo == "cancelar":
            # Botão 'cancelar tudo'
            barramento.publicar("mensagem", {"origem": "usuario", "texto": "Cancelar tudo", "canal": "hud"})
            if self.cerebro:
                resp = self.cerebro.processar_texto("cancela tudo", canal="hud_click")
                barramento.publicar("mensagem", {"origem": "jarvis", "texto": resp, "canal": "hud"})

        elif tipo == "comando_janela":
            # Comando de controle da janela (minimizar, alternar modo, fechar)
            barramento.publicar("janela", dados)
            # Pausa/retoma coleta de métricas de sistema conforme visibilidade
            if isinstance(dados, dict):
                acao = dados.get("acao", "")
                if acao in ("ocultar", "minimizar"):
                    self._pausar_metricas = True
                elif acao in ("mostrar", "restaurar"):
                    self._pausar_metricas = False

    def iniciar_transmissao_eventos(self, loop: asyncio.AbstractEventLoop) -> None:
        """Conecta o barramento de eventos síncrono ao loop assíncrono do WebSocket."""
        self._loop_eventos = loop

        def on_evento(tipo: str, dados: Any):
            if not self.conexoes_ativas or not self._loop_eventos:
                return
            payload = json.dumps({"tipo": tipo, "dados": dados}, ensure_ascii=False)
            # Agenda envio para todos os websockets ativos
            for ws in list(self.conexoes_ativas):
                asyncio.run_coroutine_threadsafe(self._enviar_ws_seguro(ws, payload), self._loop_eventos)

        self._desinscrever_bus = barramento.inscrever(on_evento)

        # Inicia coleta periódica de métricas de sistema (CPU / RAM)
        asyncio.run_coroutine_threadsafe(self._loop_metricas_sistema(), loop)

    async def _loop_metricas_sistema(self) -> None:
        """Coleta CPU e RAM a cada 2.5 segundos e publica no barramento.
        Pausa quando a janela está oculta (_pausar_metricas=True).
        Força GC se o processo ultrapassar ~280 MB de RAM."""
        try:
            import gc
            import resource
            import psutil
            while True:
                if not self._pausar_metricas:
                    cpu = psutil.cpu_percent(interval=None)
                    ram = psutil.virtual_memory().percent
                    barramento.publicar("sistema", {"cpu_percent": cpu, "ram_percent": ram})

                    # Watchdog de RAM do processo Python (~300 MB)
                    try:
                        ram_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
                        if ram_mb > 280:
                            gc.collect()
                            barramento.publicar("alerta", {"tipo": "ram_alta", "mb": round(ram_mb)})
                    except Exception:
                        pass

                await asyncio.sleep(2.5)
        except Exception:
            pass

    async def _enviar_ws_seguro(self, ws: WebSocket, payload: str) -> None:
        try:
            await ws.send_text(payload)
        except Exception:
            self.conexoes_ativas.discard(ws)

    def parar(self):
        if self._desinscrever_bus:
            self._desinscrever_bus()
            self._desinscrever_bus = None
